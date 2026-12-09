"""FeatureAdapter (A2 Table 1.1): controlled, pseudonymous feature extraction."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bahmni_assistant.config import PolicyConfig
from bahmni_assistant.domain.entities import Appointment, Patient
from bahmni_assistant.domain.validation import ValidationOutcome, validate_and_sanitize_features


class FeatureAdapter:
    """Extracts time-valid, PII-free features from existing authoritative Bahmni records."""

    @staticmethod
    def extract_from_records(
        appointment: Appointment,
        patient: Patient,
        prior_appointments: int,
        prior_no_shows: int,
        sms_opt_in: bool,
        location_name: str,
        policy: PolicyConfig,
        feature_age_hours: float = 0.0,
        notes: str = "",
    ) -> ValidationOutcome:
        """Build and validate minimized features without ever passing patient name/phone."""
        sched_dt = datetime.fromisoformat(appointment.scheduled_at.replace("Z", "+00:00"))
        appt_iso = f"{appointment.appointment_date}T{appointment.start_time}:00+00:00"
        appt_dt = datetime.fromisoformat(appt_iso)
        lead_time_days = max(0, (appt_dt.date() - sched_dt.date()).days)

        raw: dict[str, Any] = {
            "appointment_id": appointment.appointment_id,
            "pseudonymous_ref": patient.pseudonymous_ref,
            "lead_time_days": lead_time_days,
            "prior_appointments": prior_appointments,
            "prior_no_shows": prior_no_shows,
            "age_years": patient.age_years,
            "service_name": appointment.service_name,
            "service_type": appointment.service_type,
            "speciality": appointment.speciality,
            "location_name": location_name,
            "day_of_week": appt_dt.weekday(),
            "appointment_hour": appt_dt.hour,
            "sms_opt_in": sms_opt_in,
            "feature_age_hours": feature_age_hours,
            "notes": notes,
        }
        return validate_and_sanitize_features(raw, policy)
