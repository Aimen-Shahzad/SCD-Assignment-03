"""Domain entities matching Assignment 2 Table 1.1 and Section 5.1."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Existing Bahmni Appointment Entities (8 unchanged logical entities from A2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Patient:
    """Existing Bahmni Patient entity (identity stays inside authoritative module)."""

    patient_id: str
    pseudonymous_ref: str
    age_band: str
    age_years: int
    gender: str = "U"
    # PII kept strictly inside existing authoritative store; never sent to AI
    full_name: str = ""
    phone_number: str = ""


@dataclass(frozen=True)
class AppointmentService:
    """Existing AppointmentService entity."""

    service_id: str
    name: str
    duration_minutes: int
    speciality: str


@dataclass(frozen=True)
class AppointmentServiceType:
    """Existing AppointmentServiceType entity."""

    type_id: str
    service_id: str
    service_type: str
    duration_minutes: int


@dataclass(frozen=True)
class AppointmentSpeciality:
    """Existing AppointmentSpeciality entity."""

    speciality_id: str
    speciality: str


@dataclass(frozen=True)
class ServiceAvailability:
    """Existing ServiceAvailability entity."""

    availability_id: str
    service_id: str
    day_of_week: int
    start_time: str
    end_time: str
    max_load: int


@dataclass(frozen=True)
class Provider:
    """Existing Provider entity."""

    provider_id: str
    display_name: str
    role: str = "scheduler"


@dataclass(frozen=True)
class Location:
    """Existing Location entity."""

    location_id: str
    location_name: str


@dataclass
class Appointment:
    """Existing authoritative Appointment entity (never mutated by AI)."""

    appointment_id: str
    patient_id: str
    service_id: str
    service_name: str
    location_id: str
    provider_id: str | None
    scheduled_at: str
    appointment_date: str
    start_time: str
    end_time: str
    status: str = "Scheduled"
    speciality: str = "General"
    service_type: str = "Follow-up"
    booking_version: int = 1


# ---------------------------------------------------------------------------
# Proposed New AI Entities (7 new logical entities from A2 Table 5.1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ValidatedFeatures:
    """Minimized, pseudonymous, time-valid features extracted by FeatureAdapter."""

    appointment_id: str
    pseudonymous_ref: str
    lead_time_days: int
    prior_appointments: int
    prior_no_shows: int
    age_years: int
    service_name: str
    service_type: str
    speciality: str
    location_name: str
    day_of_week: int
    appointment_hour: int
    sms_opt_in: bool
    feature_age_hours: float = 0.0
    notes_sanitized: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StandardPredictionResult:
    """Standard adapter output returned by every PredictionService implementation."""

    risk_probability: float
    confidence: float
    predicted_label: int  # 1 = high no-show likelihood, 0 = likely attend
    risk_tier: str  # low | medium | high | unknown
    model_version: str
    latency_ms: float
    quality_status: str  # OK | ABSTAIN_INSUFFICIENT_DATA | FALLBACK_RULES | ERROR
    provider_name: str
    explanation: list[str] = field(default_factory=list)
    used_fallback: bool = False
    fallback_reason: str = ""


@dataclass
class AIPrediction:
    """Proposed AIPrediction entity (A2 Table 5.1)."""

    prediction_id: str
    appointment_ref: str
    model_version_ref: str
    policy_version_ref: str
    risk_probability: float
    confidence: float
    risk_tier: str
    uncertainty_label: str
    recommended_action: str
    review_status: str  # AUTO_ACCEPTED | PENDING_REVIEW | APPROVED | EDITED | REJECTED | FALLBACK
    is_ai_generated: bool
    source_label: str  # "AI Advisory" or "Deterministic Rules"
    explanation: str
    scored_at: str = field(default_factory=utc_now_iso)


@dataclass(frozen=True)
class ModelVersion:
    """Proposed ModelVersion entity (A2 Table 5.1)."""

    model_version_id: str
    provider_name: str
    artifact_hash: str
    released_at: str
    status: str = "active"


@dataclass(frozen=True)
class AIInferenceLog:
    """Proposed AIInferenceLog entity (A2 Table 5.1) - strictly PII-free."""

    log_id: str
    request_id: str
    prediction_ref: str | None
    event_key: str
    model_version: str
    outcome: str
    output_summary: str
    confidence: float | None
    latency_ms: float
    error_code: str = ""
    created_at: str = field(default_factory=utc_now_iso)


@dataclass(frozen=True)
class ReviewDecision:
    """Proposed ReviewDecision entity (A2 Table 5.1)."""

    review_id: str
    prediction_ref: str
    reviewer_ref: str
    decision: str  # ACCEPT | EDIT | REJECT | REGENERATE
    corrected_action: str
    rationale: str
    reviewed_at: str = field(default_factory=utc_now_iso)


@dataclass(frozen=True)
class OutreachAction:
    """Proposed OutreachAction entity (A2 Table 5.1) - only created after approval/policy."""

    action_id: str
    review_ref: str | None
    appointment_ref: str
    channel: str
    action_type: str
    approval_time: str
    outcome: str = "QUEUED"


@dataclass(frozen=True)
class TrainingSample:
    """Proposed TrainingSample entity (de-identified evaluation/training record)."""

    sample_id: str
    pseudonymous_ref: str
    features: dict[str, Any]
    label: int
    split: str  # train | val | test
    case_group: str = "common"  # common | rare


@dataclass(frozen=True)
class PolicyVersion:
    """Proposed PolicyVersion entity (A2 Table 5.1)."""

    policy_id: str
    risk_thresholds: dict[str, float]
    confidence_threshold: float
    approval_rule: str
    effective_at: str
