"""Authoritative BookingService (existing Bahmni behavior, AI-independent)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from bahmni_assistant.domain.entities import Appointment
from bahmni_assistant.domain.validation import ValidationError, validate_booking_request
from bahmni_assistant.storage.repository import BahmniRepository

VALID_STATUSES = {"Scheduled", "CheckedIn", "Completed", "Cancelled", "Missed"}


class BookingService:
    """Manages authoritative appointment creation and status updates (FR-01, FR-04, TC-08, TC-19)."""

    def __init__(self, repo: BahmniRepository) -> None:
        self._repo = repo

    def create_appointment(
        self,
        raw_request: dict[str, Any],
        prior_appointments: int = 3,
        prior_no_shows: int = 0,
        sms_opt_in: bool = True,
    ) -> Appointment:
        """Validate and commit an appointment before any optional AI work is queued."""
        cleaned = validate_booking_request(raw_request)
        patient = self._repo.get_patient(cleaned["patient_id"])
        if not patient:
            raise ValidationError("patient_id", f"Unknown patient '{cleaned['patient_id']}'.")
        service = self._repo.get_service(cleaned["service_id"])
        if not service:
            raise ValidationError("service_id", f"Unknown service '{cleaned['service_id']}'.")
        location = self._repo.get_location(cleaned["location_id"])
        if not location:
            raise ValidationError("location_id", f"Unknown location '{cleaned['location_id']}'.")

        start_dt = datetime.strptime(cleaned["start_time"], "%H:%M")
        end_dt = start_dt + timedelta(minutes=service.duration_minutes)

        appt = Appointment(
            appointment_id=f"APT-{uuid.uuid4().hex[:8].upper()}",
            patient_id=patient.patient_id,
            service_id=service.service_id,
            service_name=service.name,
            location_id=location.location_id,
            provider_id=cleaned["provider_id"],
            scheduled_at=datetime.now(timezone.utc).isoformat(),
            appointment_date=cleaned["appointment_date"],
            start_time=cleaned["start_time"],
            end_time=end_dt.strftime("%H:%M"),
            status="Scheduled",
            speciality=service.speciality,
            service_type=cleaned["service_type"],
            booking_version=1,
        )
        self._repo.save_appointment(
            appt,
            prior_appointments=prior_appointments,
            prior_no_shows=prior_no_shows,
            sms_opt_in=sms_opt_in,
        )
        return appt

    def transition_status(self, appointment_id: str, new_status: str) -> Appointment:
        """Change appointment status solely via authoritative scheduling rules."""
        if new_status not in VALID_STATUSES:
            raise ValidationError("status", f"Unsupported appointment status '{new_status}'.")
        return self._repo.update_appointment_status(appointment_id, new_status)
