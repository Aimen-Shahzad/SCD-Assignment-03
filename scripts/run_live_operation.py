"""Executes one complete end-to-end live operation and writes evidence logs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bahmni_assistant.config import load_app_config  # noqa: E402
from bahmni_assistant.web.app import BahmniApplication  # noqa: E402


def main() -> None:
    cfg = load_app_config()
    cfg.database_path = str(PROJECT_ROOT / "report_artifacts" / "logs" / "live_demo.db")
    cfg.audit_log_path = str(
        PROJECT_ROOT / "report_artifacts" / "logs" / "ai_inference_live.jsonl"
    )
    Path(cfg.database_path).unlink(missing_ok=True)
    Path(cfg.audit_log_path).unlink(missing_ok=True)

    app = BahmniApplication(config=cfg)
    print("STEP 1: Authoritative Booking (BookingService.create_appointment)")
    appt = app.booking_service.create_appointment(
        {
            "patient_id": "PAT-1001",
            "service_id": "SRV-CAR",
            "location_id": "LOC-MAIN",
            "provider_id": "PRV-SCH1",
            "appointment_date": "2026-12-28",
            "start_time": "09:30",
            "service_type": "Follow-up",
            "notes": "Follow-up cardiology review",
        },
        prior_appointments=6,
        prior_no_shows=3,
        sms_opt_in=False,
    )
    print(json.dumps({"appointment_id": appt.appointment_id, "status": appt.status}, indent=2))

    print("\nSTEP 2: Post-Booking Asynchronous Risk Scoring (FeatureAdapter -> AI -> SafetyPolicy)")
    assessed = app.worker.assess_appointment(appt.appointment_id)
    p = assessed.prediction
    print(
        json.dumps(
            {
                "request_id": assessed.request_id,
                "prediction_id": p.prediction_id,
                "model_version": p.model_version_ref,
                "policy_version": p.policy_version_ref,
                "source_label": p.source_label,
                "risk_probability": p.risk_probability,
                "confidence": p.confidence,
                "risk_tier": p.risk_tier,
                "recommended_action": p.recommended_action,
                "review_status": p.review_status,
                "explanation": p.explanation,
                "deterministic_checks": assessed.deterministic_checks,
            },
            indent=2,
        )
    )

    print("\nSTEP 3: Authorized Human Review (ReviewService.submit_decision)")
    rev, act = app.review_service.submit_decision(
        prediction_id=p.prediction_id,
        reviewer_id="PRV-SUP1",
        reviewer_role="supervisor",
        decision="ACCEPT",
        rationale="High prior missed visits and SMS opt-out; approve phone outreach",
        channel="Phone Call",
    )
    print(
        json.dumps(
            {
                "review_id": rev.review_id,
                "decision": rev.decision,
                "corrected_action": rev.corrected_action,
                "outreach_action_id": act.action_id if act else None,
                "outreach_outcome": act.outcome if act else None,
            },
            indent=2,
        )
    )

    print("\nSTEP 4: Restricted Monitoring Snapshot (admin role) & PII-Free Audit Log")
    snap = app.monitoring_service.get_monitoring_snapshot("admin")
    print(json.dumps(snap, indent=2))

    print("\nSTEP 5: Verify Authoritative Booking Remains Unchanged by AI")
    final_appt = app.repo.get_appointment_bundle(appt.appointment_id)["appointment"]
    print(json.dumps({"appointment_id": final_appt.appointment_id, "status": final_appt.status}))


if __name__ == "__main__":
    main()
