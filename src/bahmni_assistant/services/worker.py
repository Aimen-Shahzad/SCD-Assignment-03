"""Post-booking asynchronous scoring worker with provider factory, timeout, and fallback."""

from __future__ import annotations

import concurrent.futures
import time
import uuid
from dataclasses import dataclass
from typing import Any

from bahmni_assistant.adapters.ai_provider import PredictionService, ProviderError
from bahmni_assistant.adapters.external_provider import ExternalHTTPProvider
from bahmni_assistant.adapters.feature_adapter import FeatureAdapter
from bahmni_assistant.adapters.ml_models import (
    GradientBoostedTreeModel,
    LogisticRegressionModel,
)
from bahmni_assistant.adapters.rules_baseline import RulesOnlyBaseline
from bahmni_assistant.config import AppConfig
from bahmni_assistant.domain.entities import (
    AIPrediction,
    StandardPredictionResult,
    ValidatedFeatures,
    utc_now_iso,
)
from bahmni_assistant.domain.validation import (
    ValidationError,
    validate_and_sanitize_features,
    validate_prediction_output,
)
from bahmni_assistant.policy.safety_policy import PolicyDecision, SafetyPolicy
from bahmni_assistant.storage.audit_logger import AuditLogger, AuditWriteError
from bahmni_assistant.storage.repository import BahmniRepository


def build_provider(config: AppConfig, seed: int | None = None) -> PredictionService:
    """Instantiate configured PredictionService provider without touching business logic."""
    eff_seed = config.random_seed if seed is None else seed
    name = config.provider.lower().strip()
    if name == "rules_only":
        return RulesOnlyBaseline()
    if name == "logistic_regression":
        return LogisticRegressionModel(seed=eff_seed)
    if name == "gradient_boosted_tree":
        return GradientBoostedTreeModel(seed=eff_seed)
    if name == "external_http":
        return ExternalHTTPProvider(config)
    raise ValueError(f"Unsupported AI provider '{config.provider}'.")


@dataclass
class AssessmentRunResult:
    """Complete result returned by the post-booking assessment worker."""

    appointment_id: str
    prediction: AIPrediction
    decision: PolicyDecision
    deterministic_checks: list[str]
    request_id: str
    audit_failed: bool = False
    idempotent_replay: bool = False


class CircuitBreaker:
    """Bounded failure counter to avoid cascading timeouts when AI provider degrades."""

    def __init__(self, failure_threshold: int = 3, reset_timeout_seconds: int = 30) -> None:
        self.failure_threshold = failure_threshold
        self.reset_timeout_seconds = reset_timeout_seconds
        self.consecutive_failures = 0
        self.opened_at: float | None = None

    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if (time.monotonic() - self.opened_at) >= self.reset_timeout_seconds:
            self.consecutive_failures = 0
            self.opened_at = None
            return False
        return True

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.opened_at = time.monotonic()


class RiskAssessmentWorker:
    """Executes post-confirmation scoring with validation, fallback, idempotency, and audit."""

    def __init__(
        self,
        config: AppConfig,
        repo: BahmniRepository,
        audit_logger: AuditLogger,
        provider: PredictionService | None = None,
    ) -> None:
        self._config = config
        self._repo = repo
        self._audit = audit_logger
        self._policy = SafetyPolicy(config.policy)
        self._fallback = RulesOnlyBaseline()
        self._provider: PredictionService = provider or build_provider(config)
        self._cb = CircuitBreaker(
            failure_threshold=config.cb_failure_threshold,
            reset_timeout_seconds=config.cb_reset_timeout_seconds,
        )

    @property
    def provider(self) -> PredictionService:
        return self._provider

    def swap_provider(self, new_provider: PredictionService) -> None:
        """Replace AI provider without modifying business rules or storage."""
        self._provider = new_provider
        self._cb.record_success()

    def _call_provider_with_timeout(
        self, features: ValidatedFeatures
    ) -> StandardPredictionResult:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(self._provider.predict_risk, features)
        try:
            raw_res = future.result(timeout=self._config.timeout_seconds)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            raise ProviderError(
                "TIMEOUT",
                f"AI provider exceeded timeout of {self._config.timeout_seconds}s.",
            ) from exc
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return validate_prediction_output(raw_res, self._config.policy)

    def _run_rules_fallback(
        self, features: ValidatedFeatures, reason: str
    ) -> StandardPredictionResult:
        base = self._fallback.predict_risk(features)
        return StandardPredictionResult(
            risk_probability=base.risk_probability,
            confidence=base.confidence,
            predicted_label=base.predicted_label,
            risk_tier=base.risk_tier,
            model_version=base.model_version,
            latency_ms=base.latency_ms,
            quality_status="FALLBACK_RULES",
            provider_name="rules_only",
            explanation=base.explanation + [f"Fallback reason: {reason}"],
            used_fallback=True,
            fallback_reason=reason,
        )

    def assess_appointment(
        self,
        appointment_id: str,
        feature_age_hours: float = 0.0,
        notes: str = "",
        force_reassess: bool = False,
    ) -> AssessmentRunResult:
        """Score an already-committed appointment using repository data."""
        bundle = self._repo.get_appointment_bundle(appointment_id)
        if not bundle:
            raise ValidationError("appointment_id", f"Unknown appointment '{appointment_id}'.")

        appt = bundle["appointment"]
        patient = self._repo.get_patient(appt.patient_id)
        location = self._repo.get_location(appt.location_id)
        if not patient or not location:
            raise ValidationError("appointment_id", "Missing patient or location reference.")

        event_key = f"{appt.appointment_id}:v{appt.booking_version}"
        if not force_reassess:
            existing_pred_id = self._repo.check_idempotency(event_key)
            if existing_pred_id:
                existing_pred = self._repo.get_prediction(existing_pred_id)
                if existing_pred:
                    return AssessmentRunResult(
                        appointment_id=appointment_id,
                        prediction=existing_pred,
                        decision=PolicyDecision(
                            recommended_action=existing_pred.recommended_action,
                            review_status=existing_pred.review_status,
                            uncertainty_label=existing_pred.uncertainty_label,
                            requires_human_review=existing_pred.review_status == "PENDING_REVIEW",
                            reason="Idempotent replay of committed booking version.",
                        ),
                        deterministic_checks=["Idempotent replay; booking unchanged"],
                        request_id="IDEMPOTENT-REPLAY",
                        idempotent_replay=True,
                    )

        outcome = FeatureAdapter.extract_from_records(
            appointment=appt,
            patient=patient,
            prior_appointments=bundle["prior_appointments"],
            prior_no_shows=bundle["prior_no_shows"],
            sms_opt_in=bundle["sms_opt_in"],
            location_name=location.location_name,
            policy=self._config.policy,
            feature_age_hours=feature_age_hours,
            notes=notes,
        )
        return self._assess_validated_outcome(
            appointment_id=appointment_id,
            event_key=event_key,
            outcome_valid=outcome.valid,
            features=outcome.features,
            abstain_reason=outcome.abstain_reason,
            record_idempotency=not force_reassess,
        )

    def assess_raw_features(self, raw_features: dict[str, Any]) -> AssessmentRunResult:
        """Second validation boundary when raw features enter service directly (TC-22)."""
        request_id = f"REQ-{uuid.uuid4().hex[:8].upper()}"
        t0 = time.perf_counter()
        try:
            outcome = validate_and_sanitize_features(raw_features, self._config.policy)
        except ValidationError as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            self._audit.log_event(
                request_id=request_id,
                event_key=str(raw_features.get("appointment_id", "UNKNOWN")),
                model_version="validation-boundary",
                outcome="VALIDATION_REJECTED",
                output_summary=exc.message,
                latency_ms=latency_ms,
                error_code=exc.error_code,
            )
            raise

        appt_id = (
            outcome.features.appointment_id
            if outcome.features
            else str(raw_features.get("appointment_id", "UNKNOWN"))
        )
        return self._assess_validated_outcome(
            appointment_id=appt_id,
            event_key=f"{appt_id}:direct",
            outcome_valid=outcome.valid,
            features=outcome.features,
            abstain_reason=outcome.abstain_reason,
            record_idempotency=False,
        )

    def _persist_prediction_and_audit(
        self,
        appointment_id: str,
        event_key: str,
        request_id: str,
        res: StandardPredictionResult,
        decision: PolicyDecision,
        det_checks: list[str],
        outcome_status: str,
        output_summary: str,
        latency_ms: float,
        error_code: str,
        record_idempotency: bool,
    ) -> AssessmentRunResult:
        """Persist AIPrediction and audit log, failing closed on AuditWriteError."""
        pred = self._policy.build_prediction_record(appointment_id, res, decision)
        try:
            self._audit.log_event(
                request_id=request_id,
                event_key=event_key,
                model_version=res.model_version,
                outcome=outcome_status,
                output_summary=output_summary,
                latency_ms=latency_ms,
                confidence=res.confidence,
                prediction_ref=pred.prediction_id,
                error_code=error_code,
            )
        except AuditWriteError:
            # Fail closed for risk-based outreach when audit persistence fails (A1 Q3(c))
            pred.review_status = "AUDIT_FAILED_SUPPRESSED"
            pred.recommended_action = "NORMAL_HANDLING"
            self._repo.save_prediction(pred)
            return AssessmentRunResult(
                appointment_id=appointment_id,
                prediction=pred,
                decision=PolicyDecision(
                    recommended_action="NORMAL_HANDLING",
                    review_status="AUDIT_FAILED_SUPPRESSED",
                    uncertainty_label="Audit Unavailable (Outreach Suppressed)",
                    requires_human_review=False,
                    reason="Audit write failed; suppressed AI outreach while preserving booking.",
                ),
                deterministic_checks=det_checks,
                request_id=request_id,
                audit_failed=True,
            )

        self._repo.save_prediction(pred)
        if record_idempotency:
            self._repo.record_idempotency(event_key, pred.prediction_id, utc_now_iso())

        return AssessmentRunResult(
            appointment_id=appointment_id,
            prediction=pred,
            decision=decision,
            deterministic_checks=det_checks,
            request_id=request_id,
        )

    def _assess_validated_outcome(
        self,
        appointment_id: str,
        event_key: str,
        outcome_valid: bool,
        features: ValidatedFeatures | None,
        abstain_reason: str,
        record_idempotency: bool,
    ) -> AssessmentRunResult:
        request_id = f"REQ-{uuid.uuid4().hex[:8].upper()}"
        t0 = time.perf_counter()

        if not outcome_valid or features is None:
            abstain_res = StandardPredictionResult(
                risk_probability=0.0,
                confidence=0.0,
                predicted_label=0,
                risk_tier="unknown",
                model_version="abstention-policy",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                quality_status="ABSTAIN_INSUFFICIENT_DATA",
                provider_name="rules_only",
                explanation=[abstain_reason],
                used_fallback=False,
                fallback_reason=abstain_reason,
            )
            decision = self._policy.evaluate(abstain_res)
            return self._persist_prediction_and_audit(
                appointment_id=appointment_id,
                event_key=event_key,
                request_id=request_id,
                res=abstain_res,
                decision=decision,
                det_checks=[abstain_reason, "Booking remains confirmed"],
                outcome_status="ABSTAINED",
                output_summary=abstain_reason,
                latency_ms=abstain_res.latency_ms,
                error_code="INSUFFICIENT_OR_STALE_DATA",
                record_idempotency=False,
            )

        det_checks = self._policy.evaluate_deterministic_checks(features)
        error_code = ""
        outcome_status = "AI_SCORED"

        if not self._config.ai_enabled:
            res = self._run_rules_fallback(features, "AI feature flag is OFF")
            outcome_status = "AI_DISABLED_RULES"
        elif self._cb.is_open():
            res = self._run_rules_fallback(features, "Circuit breaker open")
            outcome_status = "CIRCUIT_BREAKER_FALLBACK"
            error_code = "CIRCUIT_OPEN"
        else:
            try:
                res = self._call_provider_with_timeout(features)
                self._cb.record_success()
                if res.provider_name == "rules_only":
                    outcome_status = "RULES_ONLY_SELECTED"
            except (ProviderError, ValidationError, Exception) as exc:
                self._cb.record_failure()
                error_code = getattr(exc, "error_code", "PROVIDER_ERROR")
                res = self._run_rules_fallback(features, str(exc))
                outcome_status = "FALLBACK_TRIGGERED"

        total_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        decision = self._policy.evaluate(res)
        summary = (
            f"tier={res.risk_tier}, prob={res.risk_probability:.4f}, "
            f"action={decision.recommended_action}, status={decision.review_status}"
        )
        return self._persist_prediction_and_audit(
            appointment_id=appointment_id,
            event_key=event_key,
            request_id=request_id,
            res=res,
            decision=decision,
            det_checks=det_checks,
            outcome_status=outcome_status,
            output_summary=summary,
            latency_ms=total_latency_ms,
            error_code=error_code,
            record_idempotency=record_idempotency,
        )
