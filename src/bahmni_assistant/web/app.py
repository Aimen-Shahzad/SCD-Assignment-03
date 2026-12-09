"""Standard-library HTTP/JSON server exposing Bahmni existing & AI-augmented workflows."""

from __future__ import annotations

import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from bahmni_assistant.adapters.ai_provider import ProviderError
from bahmni_assistant.config import AppConfig, load_app_config
from bahmni_assistant.domain.validation import ValidationError
from bahmni_assistant.services.booking_service import BookingService
from bahmni_assistant.services.monitoring_service import MonitoringService
from bahmni_assistant.services.review_service import AccessDeniedError, ReviewService
from bahmni_assistant.services.worker import RiskAssessmentWorker, build_provider
from bahmni_assistant.storage.audit_logger import AuditLogger
from bahmni_assistant.storage.repository import BahmniRepository

STATIC_DIR = Path(__file__).resolve().parent / "static"


class BahmniApplication:
    """Dependency container wiring repository, booking, AI worker, review, and monitoring."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or load_app_config()
        self.repo = BahmniRepository(self.config.database_path)
        self.repo.save_policy_version(
            self.config.policy.policy_id,
            {
                "low_max": self.config.policy.low_max,
                "medium_max": self.config.policy.medium_max,
                "high_min": self.config.policy.high_min,
            },
            self.config.policy.confidence_threshold,
            self.config.policy.effective_at,
        )
        self.audit_logger = AuditLogger(self.repo, self.config.audit_log_path)
        self.booking_service = BookingService(self.repo)
        self.worker = RiskAssessmentWorker(self.config, self.repo, self.audit_logger)
        self.review_service = ReviewService(self.repo, self.audit_logger)
        self.monitoring_service = MonitoringService(self.repo, self.audit_logger)

    def get_dashboard_state(self) -> dict[str, Any]:
        """Return aggregate state for Existing + Proposed screens."""
        appts = self.repo.list_appointments()
        preds = self.repo.list_predictions()
        pred_by_appt: dict[str, Any] = {}
        for p in preds:
            if p.appointment_ref not in pred_by_appt:
                pred_by_appt[p.appointment_ref] = p

        patients = {p.patient_id: p for p in self.repo.list_patients()}
        locations = {loc.location_id: loc.location_name for loc in self.repo.list_locations()}

        appt_rows: list[dict[str, Any]] = []
        for a in appts:
            pat = patients.get(a.patient_id)
            pred = pred_by_appt.get(a.appointment_id)
            appt_rows.append(
                {
                    "appointment_id": a.appointment_id,
                    "patient_id": a.patient_id,
                    "patient_name": pat.full_name if pat else a.patient_id,
                    "pseudonymous_ref": pat.pseudonymous_ref if pat else "ANON",
                    "service_id": a.service_id,
                    "service_name": a.service_name,
                    "service_type": a.service_type,
                    "speciality": a.speciality,
                    "location_id": a.location_id,
                    "location_name": locations.get(a.location_id, a.location_id),
                    "appointment_date": a.appointment_date,
                    "start_time": a.start_time,
                    "end_time": a.end_time,
                    "status": a.status,
                    "booking_version": a.booking_version,
                    "prediction": (
                        {
                            "prediction_id": pred.prediction_id,
                            "appointment_ref": pred.appointment_ref,
                            "risk_probability": pred.risk_probability,
                            "confidence": pred.confidence,
                            "risk_tier": pred.risk_tier,
                            "uncertainty_label": pred.uncertainty_label,
                            "recommended_action": pred.recommended_action,
                            "review_status": pred.review_status,
                            "is_ai_generated": pred.is_ai_generated,
                            "source_label": pred.source_label,
                            "model_version_ref": pred.model_version_ref,
                            "policy_version_ref": pred.policy_version_ref,
                            "explanation": pred.explanation,
                            "scored_at": pred.scored_at,
                        }
                        if pred
                        else None
                    ),
                }
            )

        return {
            "provider": self.worker.provider.provider_name,
            "model_version": self.worker.provider.model_version,
            "policy_id": self.config.policy.policy_id,
            "confidence_threshold": self.config.policy.confidence_threshold,
            "ai_enabled": self.config.ai_enabled,
            "patients": [
                {"patient_id": p.patient_id, "full_name": p.full_name, "age_band": p.age_band}
                for p in patients.values()
            ],
            "services": [
                {
                    "service_id": s.service_id,
                    "name": s.name,
                    "duration_minutes": s.duration_minutes,
                    "speciality": s.speciality,
                }
                for s in self.repo.list_services()
            ],
            "locations": [
                {"location_id": loc.location_id, "location_name": loc.location_name}
                for loc in self.repo.list_locations()
            ],
            "appointments": appt_rows,
            "reviews": [
                {
                    "review_id": r.review_id,
                    "prediction_ref": r.prediction_ref,
                    "reviewer_ref": r.reviewer_ref,
                    "decision": r.decision,
                    "corrected_action": r.corrected_action,
                    "rationale": r.rationale,
                    "reviewed_at": r.reviewed_at,
                }
                for r in self.repo.list_review_decisions()
            ],
            "outreach_actions": [
                {
                    "action_id": o.action_id,
                    "appointment_ref": o.appointment_ref,
                    "channel": o.channel,
                    "action_type": o.action_type,
                    "outcome": o.outcome,
                    "approval_time": o.approval_time,
                }
                for o in self.repo.list_outreach_actions()
            ],
        }


def make_handler(app: BahmniApplication) -> type[BaseHTTPRequestHandler]:
    """Create HTTP handler bound to BahmniApplication."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path in {"/", "/index.html"}:
                html_bytes = (STATIC_DIR / "index.html").read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if parsed.path == "/api/state":
                self._send_json(HTTPStatus.OK, app.get_dashboard_state())
                return

            if parsed.path == "/api/monitoring":
                qs = parse_qs(parsed.query)
                role = self.headers.get("X-Bahmni-Role") or qs.get("role", ["readonly"])[0]
                try:
                    snap = app.monitoring_service.get_monitoring_snapshot(role)
                    self._send_json(HTTPStatus.OK, snap)
                except AccessDeniedError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
                return

            if parsed.path == "/api/appointments":
                try:
                    appt = app.booking_service.create_appointment(
                        body,
                        prior_appointments=int(body.get("prior_appointments", 3)),
                        prior_no_shows=int(body.get("prior_no_shows", 0)),
                        sms_opt_in=bool(body.get("sms_opt_in", True)),
                    )
                    self._send_json(
                        HTTPStatus.CREATED,
                        {"appointment_id": appt.appointment_id, "status": appt.status},
                    )
                except (ValidationError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if parsed.path == "/api/appointments/status":
                try:
                    appt = app.booking_service.transition_status(
                        str(body["appointment_id"]), str(body["status"])
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {"appointment_id": appt.appointment_id, "status": appt.status},
                    )
                except (KeyError, ValidationError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if parsed.path == "/api/assess":
                appt_id = str(body.get("appointment_id", ""))
                simulate = str(body.get("simulate", ""))
                force = bool(body.get("force_reassess", False))
                feature_age = float(body.get("feature_age_hours", 0.0))

                try:
                    if simulate == "outage":

                        class _DownProvider:
                            provider_name = "simulated_outage"
                            model_version = "down-v0"

                            def predict_risk(self, _features: Any) -> Any:
                                raise ProviderError(
                                    "PROVIDER_UNAVAILABLE", "Simulated AI service outage"
                                )

                        orig = app.worker.provider
                        app.worker.swap_provider(_DownProvider())  # type: ignore[arg-type]
                        try:
                            res = app.worker.assess_appointment(appt_id, force_reassess=True)
                        finally:
                            app.worker.swap_provider(orig)
                    elif simulate == "missing_data":
                        feature_age = 999.0
                        res = app.worker.assess_appointment(
                            appt_id, feature_age_hours=feature_age, force_reassess=True
                        )
                    else:
                        res = app.worker.assess_appointment(
                            appt_id, feature_age_hours=feature_age, force_reassess=force
                        )
                except ValidationError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": exc.message})
                    return

                p = res.prediction
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "prediction_id": p.prediction_id,
                        "appointment_ref": p.appointment_ref,
                        "risk_probability": p.risk_probability,
                        "confidence": p.confidence,
                        "risk_tier": p.risk_tier,
                        "uncertainty_label": p.uncertainty_label,
                        "recommended_action": p.recommended_action,
                        "review_status": p.review_status,
                        "is_ai_generated": p.is_ai_generated,
                        "source_label": p.source_label,
                        "model_version": p.model_version_ref,
                        "explanation": p.explanation,
                        "deterministic_checks": res.deterministic_checks,
                    },
                )
                return

            if parsed.path == "/api/review":
                role = self.headers.get("X-Bahmni-Role") or str(body.get("role", "readonly"))
                try:
                    rev, act = app.review_service.submit_decision(
                        prediction_id=str(body["prediction_id"]),
                        reviewer_id=str(body.get("reviewer_id", "PRV-SCH1")),
                        reviewer_role=role,
                        decision=str(body["decision"]),
                        corrected_action=str(body.get("corrected_action", "")),
                        rationale=str(body.get("rationale", "")),
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "review_id": rev.review_id,
                            "decision": rev.decision,
                            "corrected_action": rev.corrected_action,
                            "outreach_action_id": act.action_id if act else None,
                        },
                    )
                except AccessDeniedError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                except (KeyError, ValidationError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if parsed.path == "/api/config/provider":
                provider_name = str(body.get("provider", "logistic_regression"))
                app.config.provider = provider_name
                app.worker.swap_provider(build_provider(app.config))
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "provider": app.worker.provider.provider_name,
                        "model_version": app.worker.provider.model_version,
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    return Handler


def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    """Start the local prototype web server."""
    app = BahmniApplication()
    server = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"Bahmni Smart Attendance Assistant running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    run_server(port=p)
