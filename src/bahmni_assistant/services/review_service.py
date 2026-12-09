"""ReviewService (A2 Table 1.1): RBAC-protected human review and outreach approval."""

from __future__ import annotations

import uuid

from bahmni_assistant.domain.entities import (
    OutreachAction,
    ReviewDecision,
    utc_now_iso,
)
from bahmni_assistant.domain.validation import ValidationError, sanitize_text
from bahmni_assistant.storage.audit_logger import AuditLogger
from bahmni_assistant.storage.repository import BahmniRepository

ALLOWED_REVIEW_ROLES = {"scheduler", "supervisor", "admin"}
VALID_REVIEW_DECISIONS = {"ACCEPT", "EDIT", "REJECT", "REGENERATE"}


class AccessDeniedError(PermissionError):
    """Raised when an unauthorized role accesses restricted review/monitoring functions."""


class ReviewService:
    """Governs human-in-the-loop review decisions and approved OutreachAction creation."""

    def __init__(self, repo: BahmniRepository, audit_logger: AuditLogger) -> None:
        self._repo = repo
        self._audit = audit_logger

    def list_review_queue(self, role: str) -> list[dict[str, object]]:
        """Return advisory predictions awaiting review or already reviewed."""
        if role not in ALLOWED_REVIEW_ROLES | {"readonly"}:
            raise AccessDeniedError(f"Role '{role}' cannot view the review queue.")
        preds = self._repo.list_predictions()
        queue: list[dict[str, object]] = []
        for p in preds:
            appt_bundle = self._repo.get_appointment_bundle(p.appointment_ref)
            appt = appt_bundle["appointment"] if appt_bundle else None
            queue.append(
                {
                    "prediction": p,
                    "appointment": appt,
                }
            )
        return queue

    def submit_decision(
        self,
        prediction_id: str,
        reviewer_id: str,
        reviewer_role: str,
        decision: str,
        corrected_action: str = "",
        rationale: str = "",
        channel: str = "SMS",
    ) -> tuple[ReviewDecision, OutreachAction | None]:
        """Record accept/edit/reject decision; create OutreachAction only if approved/edited."""
        if reviewer_role not in ALLOWED_REVIEW_ROLES:
            self._audit.log_event(
                request_id=f"AUTH-{uuid.uuid4().hex[:6].upper()}",
                event_key=prediction_id,
                model_version="rbac-guard",
                outcome="ACCESS_DENIED",
                output_summary=f"Unauthorized review attempt by role={reviewer_role}",
                latency_ms=0.1,
                error_code="RBAC_DENIED",
            )
            raise AccessDeniedError(
                f"Role '{reviewer_role}' is not permitted to approve or override AI results."
            )

        dec_upper = decision.upper().strip()
        if dec_upper not in VALID_REVIEW_DECISIONS:
            raise ValidationError("decision", f"Unsupported decision '{decision}'.")

        pred = self._repo.get_prediction(prediction_id)
        if not pred:
            raise ValidationError("prediction_id", f"Unknown prediction '{prediction_id}'.")

        clean_rationale = sanitize_text(rationale, "rationale", max_length=120) or "Staff review"
        clean_action = sanitize_text(
            corrected_action or pred.recommended_action, "corrected_action", max_length=64
        )

        review = ReviewDecision(
            review_id=f"REV-{uuid.uuid4().hex[:10].upper()}",
            prediction_ref=pred.prediction_id,
            reviewer_ref=reviewer_id,
            decision=dec_upper,
            corrected_action=clean_action,
            rationale=clean_rationale,
        )
        self._repo.save_review_decision(review)

        outreach: OutreachAction | None = None
        if dec_upper == "ACCEPT":
            self._repo.update_prediction_review_status(pred.prediction_id, "APPROVED")
            if pred.recommended_action != "NORMAL_HANDLING":
                outreach = OutreachAction(
                    action_id=f"ACT-{uuid.uuid4().hex[:10].upper()}",
                    review_ref=review.review_id,
                    appointment_ref=pred.appointment_ref,
                    channel=channel,
                    action_type=pred.recommended_action,
                    approval_time=utc_now_iso(),
                    outcome="APPROVED_FOR_OUTREACH",
                )
                self._repo.save_outreach_action(outreach)
        elif dec_upper == "EDIT":
            self._repo.update_prediction_review_status(
                pred.prediction_id, "EDITED", recommended_action=clean_action
            )
            if clean_action != "NORMAL_HANDLING":
                outreach = OutreachAction(
                    action_id=f"ACT-{uuid.uuid4().hex[:10].upper()}",
                    review_ref=review.review_id,
                    appointment_ref=pred.appointment_ref,
                    channel=channel,
                    action_type=clean_action,
                    approval_time=utc_now_iso(),
                    outcome="APPROVED_EDITED_OUTREACH",
                )
                self._repo.save_outreach_action(outreach)
        elif dec_upper == "REJECT":
            # Rejected results are never applied to outreach (TC-37)
            self._repo.update_prediction_review_status(
                pred.prediction_id, "REJECTED", recommended_action="NORMAL_HANDLING"
            )

        return review, outreach
