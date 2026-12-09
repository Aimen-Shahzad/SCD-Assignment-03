"""AI-specific behavioral tests: Group F (TC-26..TC-30)."""

from __future__ import annotations

from bahmni_assistant.adapters.ai_provider import PredictionService
from bahmni_assistant.adapters.ml_models import LogisticRegressionModel
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures
from bahmni_assistant.web.app import BahmniApplication


def test_tc26_consistency_across_repeated_runs(app: BahmniApplication) -> None:
    """TC-26 (AI, REQ-15): Repeated runs on identical input produce consistent probabilities."""
    model = LogisticRegressionModel(seed=42)
    app.worker.swap_provider(model)
    probs = []
    for _ in range(10):
        res = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
        probs.append(res.prediction.risk_probability)
    assert max(probs) - min(probs) <= 1e-6
    assert len(set(probs)) == 1


def test_tc27_sensitivity_to_small_input_changes(app: BahmniApplication) -> None:
    """TC-27 (AI, REQ-15): Minor spacing/casing/punctuation in notes does not flip risk."""
    app.worker.swap_provider(LogisticRegressionModel(seed=42))
    r1 = app.worker.assess_appointment(
        "APT-2026-0002", notes="Patient confirmed morning visit", force_reassess=True
    )
    r2 = app.worker.assess_appointment(
        "APT-2026-0002", notes="  patient confirmed   morning visit!! ", force_reassess=True
    )
    assert abs(r1.prediction.risk_probability - r2.prediction.risk_probability) == 0.0
    assert r1.prediction.risk_tier == r2.prediction.risk_tier


def test_tc28_boundary_and_rare_inputs(app: BahmniApplication) -> None:
    """TC-28 (AI, REQ-15): Extreme lead time & rare clinic handled without crash; lower conf."""
    model = LogisticRegressionModel(seed=42)
    rare = ValidatedFeatures(
        appointment_id="APT-RARE-1",
        pseudonymous_ref="ANON-RARE",
        lead_time_days=365,
        prior_appointments=1,
        prior_no_shows=0,
        age_years=92,
        service_name="Oncology",
        service_type="Tele-triage",
        speciality="Oncology",
        location_name="Rural Outreach",
        day_of_week=5,
        appointment_hour=22,
        sms_opt_in=False,
    )
    res = model.predict_risk(rare)
    assert 0.0 <= res.risk_probability <= 1.0
    assert res.confidence < 0.75  # Triggers human review on rare/extreme profile


def test_tc29_confidence_exactly_at_threshold(app: BahmniApplication) -> None:
    """TC-29 (AI, REQ-07): Confidence exactly == threshold follows documented >= rule."""
    thresh = app.config.policy.confidence_threshold

    class _ExactThresholdProvider(PredictionService):
        provider_name = "exact_thresh"
        model_version = "thresh-v1"

        def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
            return StandardPredictionResult(
                risk_probability=0.22,
                confidence=thresh,
                predicted_label=0,
                risk_tier="low",
                model_version=self.model_version,
                latency_ms=1.0,
                quality_status="OK",
                provider_name=self.provider_name,
            )

    app.worker.swap_provider(_ExactThresholdProvider())
    statuses = [
        app.worker.assess_appointment("APT-2026-0002", force_reassess=True).prediction.review_status
        for _ in range(3)
    ]
    assert statuses == ["AUTO_ACCEPTED", "AUTO_ACCEPTED", "AUTO_ACCEPTED"]


def test_tc30_insufficient_data_abstains_safely(app: BahmniApplication) -> None:
    """TC-30 (AI, REQ-16): Zero prior visits triggers abstention without misleading score."""
    res = app.worker.assess_appointment("APT-2026-0003", force_reassess=True)
    assert res.prediction.review_status == "ABSTAINED"
    assert res.prediction.recommended_action == "ABSTAIN_INSUFFICIENT_DATA"
    assert res.prediction.risk_tier == "unknown"
