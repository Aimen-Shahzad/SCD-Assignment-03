"""SQLite repository implementing A2 existing (8) and proposed AI (7) entities."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from bahmni_assistant.domain.entities import (
    AIInferenceLog,
    AIPrediction,
    Appointment,
    AppointmentService,
    Location,
    OutreachAction,
    Patient,
    Provider,
    ReviewDecision,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS patients (
    patient_id TEXT PRIMARY KEY,
    pseudonymous_ref TEXT UNIQUE NOT NULL,
    age_band TEXT NOT NULL,
    age_years INTEGER NOT NULL,
    gender TEXT NOT NULL,
    full_name TEXT NOT NULL,
    phone_number TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS services (
    service_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    speciality TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS locations (
    location_id TEXT PRIMARY KEY,
    location_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS providers (
    provider_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    appointment_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    service_id TEXT NOT NULL,
    service_name TEXT NOT NULL,
    location_id TEXT NOT NULL,
    provider_id TEXT,
    scheduled_at TEXT NOT NULL,
    appointment_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    status TEXT NOT NULL,
    speciality TEXT NOT NULL,
    service_type TEXT NOT NULL,
    booking_version INTEGER NOT NULL DEFAULT 1,
    prior_appointments INTEGER NOT NULL DEFAULT 3,
    prior_no_shows INTEGER NOT NULL DEFAULT 0,
    sms_opt_in INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS model_versions (
    model_version_id TEXT PRIMARY KEY,
    provider_name TEXT NOT NULL,
    artifact_hash TEXT NOT NULL,
    released_at TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_versions (
    policy_id TEXT PRIMARY KEY,
    risk_thresholds_json TEXT NOT NULL,
    confidence_threshold REAL NOT NULL,
    approval_rule TEXT NOT NULL,
    effective_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_predictions (
    prediction_id TEXT PRIMARY KEY,
    appointment_ref TEXT NOT NULL,
    model_version_ref TEXT NOT NULL,
    policy_version_ref TEXT NOT NULL,
    risk_probability REAL NOT NULL,
    confidence REAL NOT NULL,
    risk_tier TEXT NOT NULL,
    uncertainty_label TEXT NOT NULL,
    recommended_action TEXT NOT NULL,
    review_status TEXT NOT NULL,
    is_ai_generated INTEGER NOT NULL,
    source_label TEXT NOT NULL,
    explanation TEXT NOT NULL,
    scored_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_decisions (
    review_id TEXT PRIMARY KEY,
    prediction_ref TEXT NOT NULL,
    reviewer_ref TEXT NOT NULL,
    decision TEXT NOT NULL,
    corrected_action TEXT NOT NULL,
    rationale TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outreach_actions (
    action_id TEXT PRIMARY KEY,
    review_ref TEXT,
    appointment_ref TEXT NOT NULL,
    channel TEXT NOT NULL,
    action_type TEXT NOT NULL,
    approval_time TEXT NOT NULL,
    outcome TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_inference_logs (
    log_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    prediction_ref TEXT,
    event_key TEXT NOT NULL,
    model_version TEXT NOT NULL,
    outcome TEXT NOT NULL,
    output_summary TEXT NOT NULL,
    confidence REAL,
    latency_ms REAL NOT NULL,
    error_code TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    event_key TEXT PRIMARY KEY,
    prediction_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class BahmniRepository:
    """Thread-safe SQLite data access layer keeping authoritative bookings separate."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.seed_reference_data()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def seed_reference_data(self) -> None:
        """Populate synthetic Bahmni reference rows if tables are empty."""
        with self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
            if cnt > 0:
                return
            patients = [
                ("PAT-1001", "ANON-0101", "30-45", 38, "F", "Amina Tariq", "+92-300-1110101"),
                ("PAT-1002", "ANON-0102", "60+", 67, "M", "Khalid Mehmood", "+92-300-1110102"),
                ("PAT-1003", "ANON-0103", "18-29", 24, "F", "Sara Nawaz", "+92-300-1110103"),
                ("PAT-1004", "ANON-0104", "45-59", 51, "M", "Imran Qureshi", "+92-300-1110104"),
            ]
            conn.executemany(
                "INSERT INTO patients VALUES (?, ?, ?, ?, ?, ?, ?)", patients
            )
            services = [
                ("SRV-GEN", "General Medicine", 20, "Internal Medicine"),
                ("SRV-CAR", "Cardiology", 30, "Cardiology"),
                ("SRV-ORT", "Orthopedics", 25, "Orthopedics"),
                ("SRV-ONC", "Oncology", 45, "Oncology"),
                ("SRV-RAD", "Radiology", 30, "Radiology"),
            ]
            conn.executemany("INSERT INTO services VALUES (?, ?, ?, ?)", services)
            locations = [
                ("LOC-MAIN", "Main OPD"),
                ("LOC-CITY", "City Clinic"),
                ("LOC-RUR", "Rural Outreach"),
                ("LOC-DIAG", "Diagnostic Wing"),
            ]
            conn.executemany("INSERT INTO locations VALUES (?, ?)", locations)
            providers = [
                ("PRV-SCH1", "Nurse Ayesha (Scheduler)", "scheduler"),
                ("PRV-SUP1", "Dr. Bilal (Supervisor)", "supervisor"),
                ("PRV-ADM1", "System Admin", "admin"),
                ("PRV-ENG1", "ML Engineer", "model_engineer"),
                ("PRV-RDO1", "Front Desk Viewer", "readonly"),
            ]
            conn.executemany("INSERT INTO providers VALUES (?, ?, ?)", providers)

            appointments = [
                (
                    "APT-2026-0001",
                    "PAT-1001",
                    "SRV-CAR",
                    "Cardiology",
                    "LOC-MAIN",
                    "PRV-SCH1",
                    "2026-11-18T09:00:00+00:00",
                    "2026-12-18",
                    "09:30",
                    "10:00",
                    "Scheduled",
                    "Cardiology",
                    "Follow-up",
                    1,
                    6,
                    3,
                    0,
                ),
                (
                    "APT-2026-0002",
                    "PAT-1002",
                    "SRV-GEN",
                    "General Medicine",
                    "LOC-CITY",
                    "PRV-SCH1",
                    "2026-12-08T10:00:00+00:00",
                    "2026-12-10",
                    "11:00",
                    "11:20",
                    "Scheduled",
                    "Internal Medicine",
                    "Follow-up",
                    1,
                    8,
                    0,
                    1,
                ),
                (
                    "APT-2026-0003",
                    "PAT-1003",
                    "SRV-ORT",
                    "Orthopedics",
                    "LOC-RUR",
                    "PRV-SCH1",
                    "2026-11-01T08:30:00+00:00",
                    "2026-12-12",
                    "08:30",
                    "08:55",
                    "Scheduled",
                    "Orthopedics",
                    "New Visit",
                    1,
                    0,
                    0,
                    1,
                ),
            ]
            conn.executemany(
                "INSERT INTO appointments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                appointments,
            )

    def get_patient(self, patient_id: str) -> Patient | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM patients WHERE patient_id = ?", (patient_id,)
            ).fetchone()
            return Patient(**dict(row)) if row else None

    def list_patients(self) -> list[Patient]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM patients ORDER BY patient_id").fetchall()
            return [Patient(**dict(r)) for r in rows]

    def list_services(self) -> list[AppointmentService]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM services ORDER BY service_id").fetchall()
            return [AppointmentService(**dict(r)) for r in rows]

    def get_service(self, service_id: str) -> AppointmentService | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM services WHERE service_id = ?", (service_id,)
            ).fetchone()
            return AppointmentService(**dict(row)) if row else None

    def list_locations(self) -> list[Location]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM locations ORDER BY location_id").fetchall()
            return [Location(**dict(r)) for r in rows]

    def get_location(self, location_id: str) -> Location | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM locations WHERE location_id = ?", (location_id,)
            ).fetchone()
            return Location(**dict(row)) if row else None

    def get_provider(self, provider_id: str) -> Provider | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM providers WHERE provider_id = ?", (provider_id,)
            ).fetchone()
            return Provider(**dict(row)) if row else None

    def save_appointment(
        self,
        appointment: Appointment,
        prior_appointments: int = 3,
        prior_no_shows: int = 0,
        sms_opt_in: bool = True,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO appointments (
                    appointment_id, patient_id, service_id, service_name, location_id,
                    provider_id, scheduled_at, appointment_date, start_time, end_time,
                    status, speciality, service_type, booking_version,
                    prior_appointments, prior_no_shows, sms_opt_in
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    appointment.appointment_id,
                    appointment.patient_id,
                    appointment.service_id,
                    appointment.service_name,
                    appointment.location_id,
                    appointment.provider_id,
                    appointment.scheduled_at,
                    appointment.appointment_date,
                    appointment.start_time,
                    appointment.end_time,
                    appointment.status,
                    appointment.speciality,
                    appointment.service_type,
                    appointment.booking_version,
                    prior_appointments,
                    prior_no_shows,
                    1 if sms_opt_in else 0,
                ),
            )

    def get_appointment_bundle(self, appointment_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM appointments WHERE appointment_id = ?", (appointment_id,)
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            prior_appointments = int(d.pop("prior_appointments"))
            prior_no_shows = int(d.pop("prior_no_shows"))
            sms_opt_in = bool(d.pop("sms_opt_in"))
            return {
                "appointment": Appointment(**d),
                "prior_appointments": prior_appointments,
                "prior_no_shows": prior_no_shows,
                "sms_opt_in": sms_opt_in,
            }

    def list_appointments(self) -> list[Appointment]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT appointment_id, patient_id, service_id, service_name, location_id, "
                "provider_id, scheduled_at, appointment_date, start_time, end_time, status, "
                "speciality, service_type, booking_version "
                "FROM appointments ORDER BY appointment_date, start_time"
            ).fetchall()
            return [Appointment(**dict(r)) for r in rows]

    def update_appointment_status(self, appointment_id: str, new_status: str) -> Appointment:
        with self._connect() as conn:
            conn.execute(
                "UPDATE appointments SET status = ?, booking_version = booking_version + 1 "
                "WHERE appointment_id = ?",
                (new_status, appointment_id),
            )
        bundle = self.get_appointment_bundle(appointment_id)
        if not bundle:
            raise KeyError(f"Unknown appointment_id: {appointment_id}")
        return bundle["appointment"]

    def check_idempotency(self, event_key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT prediction_id FROM idempotency_keys WHERE event_key = ?", (event_key,)
            ).fetchone()
            return str(row["prediction_id"]) if row else None

    def record_idempotency(self, event_key: str, prediction_id: str, created_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO idempotency_keys VALUES (?, ?, ?)",
                (event_key, prediction_id, created_at),
            )

    def save_prediction(self, pred: AIPrediction) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ai_predictions (
                    prediction_id, appointment_ref, model_version_ref, policy_version_ref,
                    risk_probability, confidence, risk_tier, uncertainty_label,
                    recommended_action, review_status, is_ai_generated, source_label,
                    explanation, scored_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pred.prediction_id,
                    pred.appointment_ref,
                    pred.model_version_ref,
                    pred.policy_version_ref,
                    pred.risk_probability,
                    pred.confidence,
                    pred.risk_tier,
                    pred.uncertainty_label,
                    pred.recommended_action,
                    pred.review_status,
                    1 if pred.is_ai_generated else 0,
                    pred.source_label,
                    pred.explanation,
                    pred.scored_at,
                ),
            )

    def get_prediction(self, prediction_id: str) -> AIPrediction | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_predictions WHERE prediction_id = ?", (prediction_id,)
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["is_ai_generated"] = bool(d["is_ai_generated"])
            return AIPrediction(**d)

    def get_latest_prediction_for_appointment(self, appointment_id: str) -> AIPrediction | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ai_predictions WHERE appointment_ref = ? "
                "ORDER BY scored_at DESC LIMIT 1",
                (appointment_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["is_ai_generated"] = bool(d["is_ai_generated"])
            return AIPrediction(**d)

    def list_predictions(self) -> list[AIPrediction]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_predictions ORDER BY scored_at DESC"
            ).fetchall()
            out: list[AIPrediction] = []
            for row in rows:
                d = dict(row)
                d["is_ai_generated"] = bool(d["is_ai_generated"])
                out.append(AIPrediction(**d))
            return out

    def update_prediction_review_status(
        self, prediction_id: str, review_status: str, recommended_action: str | None = None
    ) -> None:
        with self._connect() as conn:
            if recommended_action is not None:
                conn.execute(
                    "UPDATE ai_predictions SET review_status = ?, recommended_action = ? "
                    "WHERE prediction_id = ?",
                    (review_status, recommended_action, prediction_id),
                )
            else:
                conn.execute(
                    "UPDATE ai_predictions SET review_status = ? WHERE prediction_id = ?",
                    (review_status, prediction_id),
                )

    def save_review_decision(self, review: ReviewDecision) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO review_decisions VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    review.review_id,
                    review.prediction_ref,
                    review.reviewer_ref,
                    review.decision,
                    review.corrected_action,
                    review.rationale,
                    review.reviewed_at,
                ),
            )

    def list_review_decisions(self) -> list[ReviewDecision]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM review_decisions ORDER BY reviewed_at DESC"
            ).fetchall()
            return [ReviewDecision(**dict(r)) for r in rows]

    def save_outreach_action(self, action: OutreachAction) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO outreach_actions VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    action.action_id,
                    action.review_ref,
                    action.appointment_ref,
                    action.channel,
                    action.action_type,
                    action.approval_time,
                    action.outcome,
                ),
            )

    def list_outreach_actions(self) -> list[OutreachAction]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM outreach_actions ORDER BY approval_time DESC"
            ).fetchall()
            return [OutreachAction(**dict(r)) for r in rows]

    def save_inference_log(self, log: AIInferenceLog) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO ai_inference_logs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    log.log_id,
                    log.request_id,
                    log.prediction_ref,
                    log.event_key,
                    log.model_version,
                    log.outcome,
                    log.output_summary,
                    log.confidence,
                    log.latency_ms,
                    log.error_code,
                    log.created_at,
                ),
            )

    def list_inference_logs(self) -> list[AIInferenceLog]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_inference_logs ORDER BY created_at DESC"
            ).fetchall()
            return [AIInferenceLog(**dict(r)) for r in rows]

    def save_policy_version(
        self, policy_id: str, thresholds: dict[str, float], conf_threshold: float, effective_at: str
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO policy_versions VALUES (?, ?, ?, ?, ?)",
                (
                    policy_id,
                    json.dumps(thresholds),
                    conf_threshold,
                    "human_review_for_high_or_low_conf",
                    effective_at,
                ),
            )
