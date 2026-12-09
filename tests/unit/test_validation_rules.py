"""Unit tests for Group A (TC-01..TC-05), Group B (TC-06), and Group C (TC-09, TC-11)."""

from __future__ import annotations

import pytest

from bahmni_assistant.adapters.ai_provider import PredictionService, ProviderError
from bahmni_assistant.adapters.rules_baseline import RulesOnlyBaseline
from bahmni_assistant.config import AppConfig
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures
from bahmni_assistant.domain.validation import (
    MAX_TEXT_LENGTH,
    ValidationError,
    validate_and_sanitize_features,
    validate_booking_request,
    validate_prediction_output,
)


def test_tc01_valid_input_accepted(
    test_config: AppConfig, valid_feature_payload: dict[str, object]
) -> None:
    """TC-01 (UT, REQ-01): Valid request with all required fields passes validation."""
    outcome = validate_and_sanitize_features(valid_feature_payload, test_config.policy)
    assert outcome.valid is True
    assert outcome.features is not None
    assert outcome.features.appointment_id == "APT-TEST-001"


@pytest.mark.parametrize("missing_field", ["appointment_id", "service_name", "lead_time_days"])
def test_tc02_missing_required_field_rejected(
    test_config: AppConfig,
    valid_feature_payload: dict[str, object],
    missing_field: str,
) -> None:
    """TC-02 (UT, REQ-01): Missing required field rejected naming the missing field."""
    payload = dict(valid_feature_payload)
    payload.pop(missing_field)
    with pytest.raises(ValidationError) as exc_info:
        validate_and_sanitize_features(payload, test_config.policy)
    assert missing_field in exc_info.value.message
    assert exc_info.value.field == missing_field


def test_tc03_wrong_data_type_rejected(
    test_config: AppConfig, valid_feature_payload: dict[str, object]
) -> None:
    """TC-03 (UT, REQ-01): Text entered where a number is required is rejected cleanly."""
    payload = dict(valid_feature_payload)
    payload["lead_time_days"] = "fourteen_days"
    with pytest.raises(ValidationError) as exc_info:
        validate_and_sanitize_features(payload, test_config.policy)
    assert exc_info.value.error_code == "TYPE_ERROR"


def test_tc04_out_of_range_and_boundaries(
    test_config: AppConfig, valid_feature_payload: dict[str, object]
) -> None:
    """TC-04 (UT, REQ-01): Below min / above max rejected; boundary values accepted."""
    below = dict(valid_feature_payload, lead_time_days=-1)
    with pytest.raises(ValidationError) as exc_below:
        validate_and_sanitize_features(below, test_config.policy)
    assert exc_below.value.error_code == "OUT_OF_RANGE"

    above = dict(valid_feature_payload, lead_time_days=366)
    with pytest.raises(ValidationError) as exc_above:
        validate_and_sanitize_features(above, test_config.policy)
    assert exc_above.value.error_code == "OUT_OF_RANGE"

    for boundary in (0, 365):
        ok = dict(valid_feature_payload, lead_time_days=boundary)
        assert validate_and_sanitize_features(ok, test_config.policy).valid is True


def test_tc05_unsafe_or_oversized_input_sanitized(
    test_config: AppConfig, valid_feature_payload: dict[str, object]
) -> None:
    """TC-05 (UT, REQ-02): Script tags stripped; oversized input rejected."""
    script_payload = dict(
        valid_feature_payload,
        notes="<script>alert('xss')</script> Patient prefers morning; DROP TABLE",
    )
    outcome = validate_and_sanitize_features(script_payload, test_config.policy)
    assert outcome.valid is True
    assert outcome.features is not None
    assert "<script>" not in outcome.features.notes_sanitized
    assert ";" not in outcome.features.notes_sanitized

    oversized = dict(valid_feature_payload, notes="X" * (MAX_TEXT_LENGTH + 25))
    with pytest.raises(ValidationError) as exc_info:
        validate_and_sanitize_features(oversized, test_config.policy)
    assert exc_info.value.error_code == "OVERSIZED_INPUT"


def test_tc06_deterministic_rules_repeatable(
    test_config: AppConfig, valid_feature_payload: dict[str, object]
) -> None:
    """TC-06 (UT, REQ-03): Rules give identical output across 10 runs on same input."""
    outcome = validate_and_sanitize_features(valid_feature_payload, test_config.policy)
    assert outcome.features is not None
    rules = RulesOnlyBaseline()
    outputs = [
        (r.risk_probability, r.confidence, r.risk_tier, r.explanation)
        for r in (rules.predict_risk(outcome.features) for _ in range(10))
    ]
    assert len(set(tuple(x) for x in (
        (p, c, t, tuple(e)) for p, c, t, e in outputs
    ))) == 1


def test_tc09_adapter_returns_standard_result_object(
    test_config: AppConfig, valid_feature_payload: dict[str, object]
) -> None:
    """TC-09 (UT, REQ-05): Adapter returns standard result with required fields."""
    class _MockProvider(PredictionService):
        provider_name = "mock_ai"
        model_version = "mock-v1"

        def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
            return StandardPredictionResult(
                risk_probability=0.42,
                confidence=0.81,
                predicted_label=0,
                risk_tier="medium",
                model_version=self.model_version,
                latency_ms=4.2,
                quality_status="OK",
                provider_name=self.provider_name,
                explanation=["Mock explanation"],
            )

    vf = validate_and_sanitize_features(valid_feature_payload, test_config.policy).features
    assert vf is not None
    res = _MockProvider().predict_risk(vf)
    assert 0.0 <= res.risk_probability <= 1.0
    assert 0.0 <= res.confidence <= 1.0
    assert res.model_version == "mock-v1"
    assert res.latency_ms >= 0.0


def test_tc11_malformed_model_response_handled(test_config: AppConfig) -> None:
    """TC-11 (UT, REQ-05): Missing/NaN/malformed model responses are rejected safely."""
    bad = StandardPredictionResult(
        risk_probability=float("nan"),
        confidence=0.8,
        predicted_label=1,
        risk_tier="high",
        model_version="bad-v1",
        latency_ms=2.0,
        quality_status="OK",
        provider_name="mock",
    )
    with pytest.raises(ValidationError):
        validate_prediction_output(bad, test_config.policy)

    with pytest.raises(ValidationError):
        validate_prediction_output(None, test_config.policy)  # type: ignore[arg-type]


def test_booking_time_format_validation() -> None:
    """Invalid start_time format in booking request must raise structured ValidationError."""
    with pytest.raises(ValidationError):
        validate_booking_request(
            {
                "patient_id": "PAT-1001",
                "service_id": "SRV-CAR",
                "location_id": "LOC-MAIN",
                "appointment_date": "2026-12-20",
                "start_time": "25:99",
            }
        )
    assert ProviderError("ERR", "msg").error_code == "ERR"
