"""Traditional deterministic rules baseline and mandatory AI fallback."""

from __future__ import annotations

import time

from bahmni_assistant.adapters.ai_provider import PredictionService
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures


class RulesOnlyBaseline(PredictionService):
    """RulesOnlyBaseline (A2 Table 1.1): lead-time and prior-missed-visit scoring."""

    provider_name = "rules_only"
    model_version = "rules-baseline-v1.0.0"

    def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
        """Compute deterministic rule-based risk score without ML dependencies."""
        t0 = time.perf_counter()
        score = 0.12
        reasons: list[str] = []

        if features.prior_appointments > 0:
            miss_rate = features.prior_no_shows / features.prior_appointments
        else:
            miss_rate = 0.0

        if features.prior_no_shows >= 2 or miss_rate >= 0.35:
            score += 0.38
            reasons.append(
                f"Prior no-show history ({features.prior_no_shows}/{features.prior_appointments})"
            )
        elif features.prior_no_shows == 1:
            score += 0.18
            reasons.append("One prior missed appointment")

        if features.lead_time_days >= 21:
            score += 0.24
            reasons.append(f"Long lead time ({features.lead_time_days} days)")
        elif features.lead_time_days >= 7:
            score += 0.10
            reasons.append(f"Moderate lead time ({features.lead_time_days} days)")

        if not features.sms_opt_in:
            score += 0.12
            reasons.append("SMS reminders disabled")

        if features.day_of_week == 0 and features.appointment_hour < 10:
            score += 0.06
            reasons.append("Early Monday slot")

        prob = round(min(0.95, max(0.05, score)), 4)
        # Rule confidence reflects distance from ambiguous 0.50 cutoff
        confidence = round(min(0.95, 0.55 + abs(prob - 0.5) * 0.8), 4)
        risk_tier = "high" if prob >= 0.65 else ("medium" if prob >= 0.35 else "low")
        if not reasons:
            reasons.append("Routine attendance profile")

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return StandardPredictionResult(
            risk_probability=prob,
            confidence=confidence,
            predicted_label=1 if prob >= 0.5 else 0,
            risk_tier=risk_tier,
            model_version=self.model_version,
            latency_ms=latency_ms,
            quality_status="OK",
            provider_name=self.provider_name,
            explanation=reasons,
            used_fallback=False,
        )
