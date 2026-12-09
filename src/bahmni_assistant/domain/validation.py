"""Deterministic input sanitization, bounds checking, and output validation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bahmni_assistant.config import PolicyConfig
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures

ALLOWED_SERVICES = {
    "General Medicine",
    "Cardiology",
    "Orthopedics",
    "Pediatrics",
    "Dermatology",
    "Diagnostics",
    "Radiology",
    "Oncology",
}
ALLOWED_SERVICE_TYPES = {"New Visit", "Follow-up", "Procedure", "Lab Review", "Tele-triage"}
ALLOWED_RISK_TIERS = {"low", "medium", "high", "unknown"}
MAX_TEXT_LENGTH = 120

_SCRIPT_OR_HTML_RE = re.compile(r"<\s*/?\s*script[^>]*>|<[^>]+>", re.IGNORECASE)
_UNSAFE_CHARS_RE = re.compile(r"[;\x00-\x08\x0b\x0c\x0e-\x1f]")


class ValidationError(ValueError):
    """Structured validation error carrying field name and safe user message."""

    def __init__(self, field: str, message: str, error_code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message)
        self.field = field
        self.message = message
        self.error_code = error_code


@dataclass(frozen=True)
class ValidationOutcome:
    """Result of validating input features before calling AI."""

    valid: bool
    features: ValidatedFeatures | None = None
    abstain_reason: str = ""
    missing_fields: tuple[str, ...] = ()


def sanitize_text(value: Any, field: str, max_length: int = MAX_TEXT_LENGTH) -> str:
    """Clean or reject unsafe/oversized strings (TC-05)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(field, f"Field '{field}' must be text.", "TYPE_ERROR")
    cleaned = _SCRIPT_OR_HTML_RE.sub("", value)
    cleaned = _UNSAFE_CHARS_RE.sub("", cleaned).strip()
    if len(cleaned) > max_length:
        raise ValidationError(
            field,
            f"Field '{field}' exceeds maximum length of {max_length} characters.",
            "OVERSIZED_INPUT",
        )
    return cleaned


def _require_int(raw: dict[str, Any], field: str, min_val: int, max_val: int) -> int:
    if field not in raw or raw[field] is None or raw[field] == "":
        raise ValidationError(field, f"Missing required field: '{field}'.", "MISSING_FIELD")
    val = raw[field]
    if isinstance(val, bool) or not isinstance(val, int):
        if isinstance(val, str):
            try:
                val = int(val)
            except ValueError as exc:
                raise ValidationError(
                    field, f"Field '{field}' must be an integer, got '{raw[field]}'.", "TYPE_ERROR"
                ) from exc
        else:
            raise ValidationError(
                field, f"Field '{field}' must be an integer.", "TYPE_ERROR"
            )
    if val < min_val or val > max_val:
        raise ValidationError(
            field,
            f"Field '{field}'={val} is out of allowed range [{min_val}, {max_val}].",
            "OUT_OF_RANGE",
        )
    return val


def _require_float(raw: dict[str, Any], field: str, min_val: float, max_val: float) -> float:
    if field not in raw or raw[field] is None or raw[field] == "":
        raise ValidationError(field, f"Missing required field: '{field}'.", "MISSING_FIELD")
    val = raw[field]
    if isinstance(val, bool):
        raise ValidationError(field, f"Field '{field}' must be numeric.", "TYPE_ERROR")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            field, f"Field '{field}' must be numeric, got '{val}'.", "TYPE_ERROR"
        ) from exc
    if math.isnan(num) or math.isinf(num) or num < min_val or num > max_val:
        raise ValidationError(
            field,
            f"Field '{field}'={num} is out of allowed range [{min_val}, {max_val}].",
            "OUT_OF_RANGE",
        )
    return num


def _require_str(raw: dict[str, Any], field: str, max_length: int = MAX_TEXT_LENGTH) -> str:
    if field not in raw or raw[field] is None or str(raw[field]).strip() == "":
        raise ValidationError(field, f"Missing required field: '{field}'.", "MISSING_FIELD")
    cleaned = sanitize_text(str(raw[field]), field, max_length=max_length)
    if not cleaned:
        raise ValidationError(
            field, f"Field '{field}' became empty after sanitization.", "UNSAFE_INPUT"
        )
    return cleaned


def validate_booking_request(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate incoming booking payload for existing authoritative scheduling."""
    patient_id = _require_str(raw, "patient_id", max_length=64)
    service_id = _require_str(raw, "service_id", max_length=64)
    appointment_date = _require_str(raw, "appointment_date", max_length=32)
    try:
        datetime.strptime(appointment_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValidationError(
            "appointment_date",
            "Field 'appointment_date' must use YYYY-MM-DD format.",
            "INVALID_FORMAT",
        ) from exc
    start_time = _require_str(raw, "start_time", max_length=16)
    try:
        datetime.strptime(start_time, "%H:%M")
    except ValueError as exc:
        raise ValidationError(
            "start_time",
            "Field 'start_time' must use HH:MM 24-hour format.",
            "INVALID_FORMAT",
        ) from exc
    location_id = _require_str(raw, "location_id", max_length=64)
    provider_id = sanitize_text(str(raw.get("provider_id", "")), "provider_id", 64) or None
    service_type = sanitize_text(
        str(raw.get("service_type", "Follow-up")), "service_type", 64
    )
    notes = sanitize_text(str(raw.get("notes", "")), "notes", MAX_TEXT_LENGTH)
    return {
        "patient_id": patient_id,
        "service_id": service_id,
        "appointment_date": appointment_date,
        "start_time": start_time,
        "location_id": location_id,
        "provider_id": provider_id,
        "service_type": service_type or "Follow-up",
        "notes": notes,
    }


def validate_and_sanitize_features(
    raw: dict[str, Any],
    policy: PolicyConfig,
) -> ValidationOutcome:
    """Validate and sanitize feature dictionary before any AI call (TC-01..TC-05, TC-22, TC-30)."""
    appointment_id = _require_str(raw, "appointment_id", max_length=64)
    pseudonymous_ref = _require_str(raw, "pseudonymous_ref", max_length=64)
    service_name = _require_str(raw, "service_name", max_length=64)
    service_type = _require_str(raw, "service_type", max_length=64)
    speciality = _require_str(raw, "speciality", max_length=64)
    location_name = _require_str(raw, "location_name", max_length=64)

    lead_time_days = _require_int(raw, "lead_time_days", 0, 365)
    prior_appointments = _require_int(raw, "prior_appointments", 0, 500)
    prior_no_shows = _require_int(raw, "prior_no_shows", 0, 500)
    if prior_no_shows > prior_appointments:
        raise ValidationError(
            "prior_no_shows",
            "prior_no_shows cannot exceed prior_appointments.",
            "INCONSISTENT_HISTORY",
        )
    age_years = _require_int(raw, "age_years", 0, 120)
    day_of_week = _require_int(raw, "day_of_week", 0, 6)
    appointment_hour = _require_int(raw, "appointment_hour", 0, 23)
    feature_age_hours = _require_float(
        {**{"feature_age_hours": 0.0}, **raw}, "feature_age_hours", 0.0, 10000.0
    )

    sms_raw = raw.get("sms_opt_in", True)
    if not isinstance(sms_raw, bool):
        raise ValidationError("sms_opt_in", "Field 'sms_opt_in' must be boolean.", "TYPE_ERROR")

    notes_sanitized = sanitize_text(raw.get("notes", ""), "notes", MAX_TEXT_LENGTH)

    if feature_age_hours > policy.max_feature_age_hours:
        return ValidationOutcome(
            valid=False,
            abstain_reason=(
                f"Stale feature snapshot ({feature_age_hours:.1f}h > "
                f"{policy.max_feature_age_hours}h limit)."
            ),
            missing_fields=("fresh_features",),
        )

    if prior_appointments < policy.min_historical_visits_for_ai:
        return ValidationOutcome(
            valid=False,
            abstain_reason=(
                f"Insufficient historical visits ({prior_appointments} < "
                f"{policy.min_historical_visits_for_ai} required)."
            ),
            missing_fields=("prior_appointments",),
        )

    features = ValidatedFeatures(
        appointment_id=appointment_id,
        pseudonymous_ref=pseudonymous_ref,
        lead_time_days=lead_time_days,
        prior_appointments=prior_appointments,
        prior_no_shows=prior_no_shows,
        age_years=age_years,
        service_name=service_name,
        service_type=service_type,
        speciality=speciality,
        location_name=location_name,
        day_of_week=day_of_week,
        appointment_hour=appointment_hour,
        sms_opt_in=sms_raw,
        feature_age_hours=feature_age_hours,
        notes_sanitized=notes_sanitized,
    )
    return ValidationOutcome(valid=True, features=features)


def validate_prediction_output(
    result: StandardPredictionResult,
    policy: PolicyConfig,
) -> StandardPredictionResult:
    """Validate AI output bounds and policy invariants after inference (TC-07, TC-11, TC-23)."""
    if not isinstance(result, StandardPredictionResult):
        raise ValidationError("result", "Malformed prediction result object.", "MALFORMED_OUTPUT")

    for name, val in (
        ("risk_probability", result.risk_probability),
        ("confidence", result.confidence),
        ("latency_ms", result.latency_ms),
    ):
        if not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val):
            raise ValidationError(name, f"Invalid numeric output '{name}'.", "INVALID_OUTPUT")

    if not (0.0 <= result.risk_probability <= 1.0):
        raise ValidationError(
            "risk_probability",
            f"risk_probability={result.risk_probability} outside [0.0, 1.0].",
            "PROBABILITY_OUT_OF_BOUNDS",
        )
    if not (0.0 <= result.confidence <= 1.0):
        raise ValidationError(
            "confidence",
            f"confidence={result.confidence} outside [0.0, 1.0].",
            "CONFIDENCE_OUT_OF_BOUNDS",
        )
    if result.risk_tier not in ALLOWED_RISK_TIERS:
        raise ValidationError(
            "risk_tier",
            f"Invalid risk_tier '{result.risk_tier}'.",
            "INVALID_CATEGORY",
        )
    if result.predicted_label not in (0, 1):
        raise ValidationError(
            "predicted_label",
            f"Invalid predicted_label '{result.predicted_label}'.",
            "INVALID_CATEGORY",
        )
    if not result.model_version or not result.model_version.strip():
        raise ValidationError("model_version", "Missing model_version.", "MALFORMED_OUTPUT")
    return result
