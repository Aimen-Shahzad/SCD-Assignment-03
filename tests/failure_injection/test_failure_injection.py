"""Failure injection tests: Group E (TC-20..TC-25) plus audit fail-closed check."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from bahmni_assistant.adapters.ai_provider import PredictionService, ProviderError
from bahmni_assistant.adapters.external_provider import ExternalHTTPProvider
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures
from bahmni_assistant.domain.validation import ValidationError
from bahmni_assistant.web.app import BahmniApplication


def test_tc20_model_or_api_unavailable(app: BahmniApplication) -> None:
    """TC-20 (FI, REQ-13): Unavailable provider triggers fallback and keeps booking usable."""

    class _OfflineProvider(PredictionService):
        provider_name = "offline_api"
        model_version = "offline-v1"

        def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
            raise ProviderError("PROVIDER_UNAVAILABLE", "Connection refused")

    app.worker.swap_provider(_OfflineProvider())
    res = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    assert res.prediction.review_status == "FALLBACK"
    assert res.prediction.source_label == "Deterministic Rules"
    assert app.repo.get_appointment_bundle("APT-2026-0001")["appointment"].status == "Scheduled"


def test_tc21_slow_response_exceeds_target_latency(app: BahmniApplication) -> None:
    """TC-21 (FI, REQ-13): Delay beyond target/timeout enforces fallback and logs slow/timeout."""
    app.config.timeout_seconds = 0.08
    app.config.target_latency_ms = 50

    class _SlowProvider(PredictionService):
        provider_name = "slow_api"
        model_version = "slow-v1"

        def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
            time.sleep(0.30)
            return StandardPredictionResult(
                risk_probability=0.5,
                confidence=0.8,
                predicted_label=1,
                risk_tier="medium",
                model_version=self.model_version,
                latency_ms=300.0,
                quality_status="OK",
                provider_name=self.provider_name,
            )

    app.worker.swap_provider(_SlowProvider())
    res = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)
    assert res.prediction.review_status == "FALLBACK"
    assert any(log.error_code == "TIMEOUT" for log in app.repo.list_inference_logs())


def test_tc22_partial_data_reaches_service_directly(app: BahmniApplication) -> None:
    """TC-22 (FI, REQ-01): Bypassing form check still fails at second validation boundary."""
    partial = {"appointment_id": "APT-PARTIAL", "lead_time_days": 5}
    with pytest.raises(ValidationError):
        app.worker.assess_raw_features(partial)
    logs = app.repo.list_inference_logs()
    assert any(log.outcome == "VALIDATION_REJECTED" for log in logs)


def test_tc23_output_violates_business_rule(app: BahmniApplication) -> None:
    """TC-23 (FI, REQ-03): Invalid category / impossible value blocked and fallback applied."""

    class _ImpossibleOutputProvider(PredictionService):
        provider_name = "broken_llm"
        model_version = "broken-v1"

        def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
            return StandardPredictionResult(
                risk_probability=0.55,
                confidence=0.90,
                predicted_label=1,
                risk_tier="AUTO_CANCEL_PATIENT",  # Forbidden / invalid category
                model_version=self.model_version,
                latency_ms=2.0,
                quality_status="OK",
                provider_name=self.provider_name,
            )

    app.worker.swap_provider(_ImpossibleOutputProvider())
    res = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    assert res.prediction.review_status == "FALLBACK"
    assert res.decision.booking_mutation_permitted is False


def test_tc24_sensitive_data_stripped_before_external_call(app: BahmniApplication) -> None:
    """TC-24 (FI, REQ-14): Sensitive PII fields stripped before outbound external payload."""
    ext = ExternalHTTPProvider(app.config)
    vf = ValidatedFeatures(
        appointment_id="APT-900",
        pseudonymous_ref="ANON-900",
        lead_time_days=5,
        prior_appointments=3,
        prior_no_shows=0,
        age_years=40,
        service_name="Cardiology",
        service_type="Follow-up",
        speciality="Cardiology",
        location_name="Main OPD",
        day_of_week=1,
        appointment_hour=10,
        sms_opt_in=True,
    )
    safe_payload, stripped = ext.build_outbound_payload(
        vf,
        extra_payload={
            "full_name": "Amina Tariq",
            "phone_number": "+92-300-1110101",
            "email": "amina@example.com",
        },
    )
    assert "full_name" not in safe_payload
    assert "phone_number" not in safe_payload
    assert "email" not in safe_payload
    assert set(stripped) == {"full_name", "phone_number", "email"}


def test_tc25_invalid_api_credentials_handled_without_leak(
    app: BahmniApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TC-25 (FI, REQ-13): Wrong API key triggers fallback and is never leaked in logs."""
    fake_secret = "invalid-super-secret-token-9988"
    monkeypatch.setenv("BAHMNI_EXTERNAL_ENDPOINT", "https://example.invalid/predict")
    monkeypatch.setenv("BAHMNI_EXTERNAL_API_KEY", fake_secret)
    app.worker.swap_provider(ExternalHTTPProvider(app.config))

    res = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)
    assert res.prediction.review_status == "FALLBACK"
    log_contents = Path(app.config.audit_log_path).read_text(encoding="utf-8")
    assert fake_secret not in log_contents
    assert any(log.error_code == "AUTH_ERROR" for log in app.repo.list_inference_logs())
    os.environ.pop("BAHMNI_EXTERNAL_API_KEY", None)


def test_audit_failure_during_abstention_fails_closed(app: BahmniApplication) -> None:
    """Audit write failure during insufficient-data abstention must not crash."""
    app.audit_logger.fail_writes_for_test = True
    res = app.worker.assess_appointment("APT-2026-0003", force_reassess=True)
    assert res.audit_failed is True
    assert res.prediction.review_status == "AUDIT_FAILED_SUPPRESSED"
