"""Integration tests: Groups B (TC-07..08), C (TC-10,12..14), D (TC-16..19), I (TC-38..39)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from eval.run_evaluation import run_evaluation

from bahmni_assistant.adapters.ai_provider import PredictionService
from bahmni_assistant.adapters.ml_models import LogisticRegressionModel
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures
from bahmni_assistant.services.worker import build_provider
from bahmni_assistant.web.app import BahmniApplication


class _FixedMockProvider(PredictionService):
    def __init__(
        self,
        prob: float = 0.25,
        confidence: float = 0.85,
        tier: str = "low",
        delay_s: float = 0.0,
        version: str = "mock-v1.0",
    ) -> None:
        self.provider_name = "mock_ai"
        self.model_version = version
        self._prob = prob
        self._conf = confidence
        self._tier = tier
        self._delay = delay_s

    def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
        if self._delay > 0:
            time.sleep(self._delay)
        return StandardPredictionResult(
            risk_probability=self._prob,
            confidence=self._conf,
            predicted_label=1 if self._prob >= 0.5 else 0,
            risk_tier=self._tier,
            model_version=self.model_version,
            latency_ms=self._delay * 1000.0 + 1.5,
            quality_status="OK",
            provider_name=self.provider_name,
            explanation=["Mock prediction"],
        )


def test_tc07_rule_violating_ai_output_blocked(app: BahmniApplication) -> None:
    """TC-07 (IT, REQ-03): Out-of-bounds/invalid AI output is blocked; fallback used and logged."""
    app.worker.swap_provider(_FixedMockProvider(prob=1.75, confidence=0.9, tier="high"))
    res = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    assert res.prediction.review_status == "FALLBACK"
    assert res.prediction.source_label == "Deterministic Rules"
    logs = app.repo.list_inference_logs()
    assert any(log.outcome == "FALLBACK_TRIGGERED" for log in logs)


def test_tc08_core_workflow_runs_with_ai_off(app: BahmniApplication) -> None:
    """TC-08 (IT, REQ-04): With AI flag OFF, booking commits and rules baseline runs."""
    app.config.ai_enabled = False
    appt = app.booking_service.create_appointment(
        {
            "patient_id": "PAT-1001",
            "service_id": "SRV-CAR",
            "location_id": "LOC-MAIN",
            "appointment_date": "2026-12-21",
            "start_time": "10:00",
        }
    )
    assert appt.status == "Scheduled"
    res = app.worker.assess_appointment(appt.appointment_id)
    assert res.prediction.source_label == "Deterministic Rules"
    assert res.prediction.model_version_ref == "rules-baseline-v1.0.0"


def test_tc10_provider_swapped_by_config_only(app: BahmniApplication) -> None:
    """TC-10 (IT, REQ-06): Swapping provider in config changes model_version without code edits."""
    app.config.provider = "logistic_regression"
    app.worker.swap_provider(build_provider(app.config))
    r1 = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)

    app.config.provider = "gradient_boosted_tree"
    app.worker.swap_provider(build_provider(app.config))
    r2 = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)

    assert r1.prediction.model_version_ref == "logreg-v1.0.0"
    assert r2.prediction.model_version_ref == "gbt-v1.0.0"


def test_tc12_high_confidence_auto_accepted(app: BahmniApplication) -> None:
    """TC-12 (IT, REQ-07): Confidence = threshold + 0.05 auto-accepted without review."""
    thresh = app.config.policy.confidence_threshold
    app.worker.swap_provider(_FixedMockProvider(prob=0.20, confidence=thresh + 0.05, tier="low"))
    res = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)
    assert res.prediction.review_status == "AUTO_ACCEPTED"


def test_tc13_low_confidence_goes_to_human_review(app: BahmniApplication) -> None:
    """TC-13 (IT, REQ-07): Confidence = threshold - 0.05 routes to Pending Review queue."""
    thresh = app.config.policy.confidence_threshold
    app.worker.swap_provider(_FixedMockProvider(prob=0.45, confidence=thresh - 0.05, tier="medium"))
    res = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)
    assert res.prediction.review_status == "PENDING_REVIEW"
    assert app.repo.list_outreach_actions() == []


def test_tc14_timeout_triggers_fallback_quickly(app: BahmniApplication) -> None:
    """TC-14 (IT, REQ-08): Timeout cancels waiting at timeout and returns fallback."""
    app.config.timeout_seconds = 0.10
    app.worker.swap_provider(_FixedMockProvider(delay_s=1.2))
    t0 = time.perf_counter()
    res = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)
    elapsed = time.perf_counter() - t0
    assert res.prediction.review_status == "FALLBACK"
    assert elapsed < 0.50, f"Worker blocked past timeout ({elapsed:.2f}s)!"
    assert any(log.error_code == "TIMEOUT" for log in app.repo.list_inference_logs())


def test_tc16_ai_result_stored_with_metadata(app: BahmniApplication) -> None:
    """TC-16 (IT, REQ-10): Stored AIPrediction holds score, confidence, version, time, link."""
    app.worker.swap_provider(LogisticRegressionModel(seed=42))
    res = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    stored = app.repo.get_prediction(res.prediction.prediction_id)
    assert stored is not None
    assert stored.appointment_ref == "APT-2026-0001"
    assert stored.model_version_ref == "logreg-v1.0.0"
    assert 0.0 <= stored.confidence <= 1.0
    assert stored.scored_at


def test_tc17_logging_complete_and_pii_safe(app: BahmniApplication) -> None:
    """TC-17 (IT, REQ-11): Audit log records metadata and excludes patient names/phones/keys."""
    app.worker.swap_provider(LogisticRegressionModel(seed=42))
    app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    log_text = Path(app.config.audit_log_path).read_text(encoding="utf-8")
    entry = json.loads(log_text.strip().splitlines()[-1])
    assert entry["request_id"]
    assert entry["model_version"] == "logreg-v1.0.0"
    assert entry["confidence"] is not None
    assert entry["latency_ms"] >= 0.0
    assert "Amina Tariq" not in log_text
    assert "+92-300-1110101" not in log_text


def test_tc18_human_review_saved_as_feedback(app: BahmniApplication) -> None:
    """TC-18 (IT, REQ-12): Accept and Edit decisions persist with reviewer & corrected value."""
    app.worker.swap_provider(_FixedMockProvider(prob=0.78, confidence=0.60, tier="high"))
    r1 = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    r2 = app.worker.assess_appointment("APT-2026-0002", force_reassess=True)

    rev1, act1 = app.review_service.submit_decision(
        r1.prediction.prediction_id, "PRV-SCH1", "scheduler", "ACCEPT", rationale="Confirmed"
    )
    rev2, act2 = app.review_service.submit_decision(
        r2.prediction.prediction_id,
        "PRV-SUP1",
        "supervisor",
        "EDIT",
        corrected_action="NORMAL_HANDLING",
        rationale="Patient confirmed by phone",
    )
    assert rev1.decision == "ACCEPT" and act1 is not None
    assert rev2.decision == "EDIT" and act2 is None
    updated_p2 = app.repo.get_prediction(r2.prediction.prediction_id)
    assert updated_p2 is not None and updated_p2.recommended_action == "NORMAL_HANDLING"


def test_tc19_existing_records_unchanged_by_ai(app: BahmniApplication) -> None:
    """TC-19 (IT, REQ-04): Authoritative Appointment record is untouched by AI scoring."""
    before = app.repo.get_appointment_bundle("APT-2026-0001")["appointment"]
    app.worker.swap_provider(_FixedMockProvider(prob=0.95, confidence=0.95, tier="high"))
    app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
    after = app.repo.get_appointment_bundle("APT-2026-0001")["appointment"]
    assert before == after


def test_tc38_and_tc39_evaluation_reproducible(tmp_path: Path) -> None:
    """TC-38 & TC-39 (IT, REQ-20): Fixed-seed evaluation outputs metrics identically twice."""
    r1 = run_evaluation(seed=42, n_samples=600, out_dir=tmp_path / "run1")
    r2 = run_evaluation(seed=42, n_samples=600, out_dir=tmp_path / "run2")
    assert "rules_only" in r1["models"] and "gradient_boosted_tree" in r1["models"]
    assert (
        r1["models"]["rules_only"]["overall"]["auroc"]
        == r2["models"]["rules_only"]["overall"]["auroc"]
    )
    assert (
        r1["models"]["gradient_boosted_tree"]["overall"]["auroc"]
        == r2["models"]["gradient_boosted_tree"]["overall"]["auroc"]
    )
    assert (tmp_path / "run1" / "evaluation_results.json").exists()
    assert (tmp_path / "run1" / "evaluation_cases.csv").exists()
