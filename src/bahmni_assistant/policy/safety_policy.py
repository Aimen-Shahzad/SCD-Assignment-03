"""SafetyPolicy (A2 Table 1.1): deterministic outreach rules and invariant guards."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from bahmni_assistant.config import PolicyConfig
from bahmni_assistant.domain.entities import (
    AIPrediction,
    StandardPredictionResult,
    ValidatedFeatures,
)


@dataclass(frozen=True)
class PolicyDecision:
    """Deterministic outcome computed from policy config + validated prediction."""

    recommended_action: str
    review_status: str  # AUTO_ACCEPTED | PENDING_REVIEW | FALLBACK | ABSTAINED
    uncertainty_label: str
    requires_human_review: bool
    reason: str
    booking_mutation_permitted: bool = False  # Always False (FR-04)


class SafetyPolicy:
    """Deterministic business rules outside AI (FR-03, FR-04, AIR-01, TC-06..TC-13, TC-29)."""

    def __init__(self, policy: PolicyConfig) -> None:
        self._policy = policy

    @property
    def policy_id(self) -> str:
        return self._policy.policy_id

    def evaluate_deterministic_checks(self, features: ValidatedFeatures) -> list[str]:
        """Return neutral rule-based clinical/scheduling checks (displayed in teal in UI)."""
        checks: list[str] = [
            f"Booking remains confirmed (auto-cancel prohibited: {not self._policy.allow_auto_cancel})",
            f"Prior visits: {features.prior_appointments} (no-shows: {features.prior_no_shows})",
            f"Lead time: {features.lead_time_days} days",
            "SMS reminder opted in" if features.sms_opt_in else "Patient opted out of SMS",
        ]
        return checks

    def evaluate(self, result: StandardPredictionResult) -> PolicyDecision:
        """Apply deterministic policy rules to a validated prediction result."""
        if result.quality_status == "ABSTAIN_INSUFFICIENT_DATA":
            return PolicyDecision(
                recommended_action="ABSTAIN_INSUFFICIENT_DATA",
                review_status="ABSTAINED",
                uncertainty_label="Insufficient Data",
                requires_human_review=False,
                reason=result.fallback_reason or "Insufficient historical records for AI scoring.",
                booking_mutation_permitted=False,
            )

        if result.used_fallback or result.quality_status == "FALLBACK_RULES":
            action = (
                "SMS_REMINDER"
                if result.risk_tier in {"medium", "high"}
                else "NORMAL_HANDLING"
            )
            return PolicyDecision(
                recommended_action=action,
                review_status="FALLBACK",
                uncertainty_label="Rules Fallback Active",
                requires_human_review=result.risk_tier == "high",
                reason=result.fallback_reason or "Traditional rules-only fallback applied.",
                booking_mutation_permitted=False,
            )

        # Deterministic confidence boundary check (TC-12, TC-13, TC-29)
        low_confidence = result.confidence < self._policy.confidence_threshold
        high_risk_gate = (
            self._policy.require_review_for_high_risk and result.risk_tier == "high"
        )

        if low_confidence:
            return PolicyDecision(
                recommended_action="STAFF_OUTREACH_REVIEW",
                review_status="PENDING_REVIEW",
                uncertainty_label=(
                    f"Low Confidence ({result.confidence:.2f} < "
                    f"{self._policy.confidence_threshold:.2f})"
                ),
                requires_human_review=True,
                reason="Confidence below policy threshold; routed to Human Review queue.",
                booking_mutation_permitted=False,
            )

        if high_risk_gate:
            return PolicyDecision(
                recommended_action="STAFF_OUTREACH_REVIEW",
                review_status="PENDING_REVIEW",
                uncertainty_label=f"High Risk Requires Staff Approval (conf {result.confidence:.2f})",
                requires_human_review=True,
                reason="High no-show risk requires authorized staff approval before outreach.",
                booking_mutation_permitted=False,
            )

        action = "SMS_REMINDER" if result.risk_tier == "medium" else "NORMAL_HANDLING"
        if action not in self._policy.allowed_recommendations:
            action = "NORMAL_HANDLING"

        return PolicyDecision(
            recommended_action=action,
            review_status="AUTO_ACCEPTED",
            uncertainty_label=f"Adequate Confidence ({result.confidence:.2f})",
            requires_human_review=False,
            reason="Confidence meets threshold and deterministic policy permits routine handling.",
            booking_mutation_permitted=False,
        )

    def build_prediction_record(
        self,
        appointment_id: str,
        result: StandardPredictionResult,
        decision: PolicyDecision,
    ) -> AIPrediction:
        """Construct an AIPrediction entity with explicit AI vs Rules attribution."""
        is_ai = result.provider_name != "rules_only" and not result.used_fallback
        source_label = "AI Advisory" if is_ai else "Deterministic Rules"
        return AIPrediction(
            prediction_id=f"PRED-{uuid.uuid4().hex[:10].upper()}",
            appointment_ref=appointment_id,
            model_version_ref=result.model_version,
            policy_version_ref=self._policy.policy_id,
            risk_probability=result.risk_probability,
            confidence=result.confidence,
            risk_tier=result.risk_tier,
            uncertainty_label=decision.uncertainty_label,
            recommended_action=decision.recommended_action,
            review_status=decision.review_status,
            is_ai_generated=is_ai,
            source_label=source_label,
            explanation="; ".join(result.explanation),
        )
