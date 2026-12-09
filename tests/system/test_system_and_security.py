"""System, UI, performance, and security tests: Groups G (TC-31..34) & H (TC-15, TC-35..37)."""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from bahmni_assistant.adapters.ml_models import LogisticRegressionModel
from bahmni_assistant.config import PROJECT_ROOT
from bahmni_assistant.web.app import BahmniApplication, make_handler


def _start_test_server(app: BahmniApplication) -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def _http_json(
    url: str, method: str = "GET", payload: dict[str, object] | None = None, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, object]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_tc15_and_tc35_to_tc37_end_to_end_ui_and_api(app: BahmniApplication) -> None:
    """TC-15, TC-35, TC-36, TC-37 (ST, REQ-09, REQ-19): Full E2E booking -> AI -> fallback -> review."""
    app.worker.swap_provider(LogisticRegressionModel(seed=42))
    server, base = _start_test_server(app)
    try:
        # UI HTML loads and contains AI & fallback screen states
        html = urllib.request.urlopen(f"{base}/").read().decode("utf-8")
        for label in (
            "Attendance Risk Queue",
            "Risk Detail",
            "Human Review",
            "AI Unavailable",
            "Insufficient Data",
            "Model Monitoring",
        ):
            assert label in html

        # 1. Create booking via API (TC-15)
        code, created = _http_json(
            f"{base}/api/appointments",
            method="POST",
            payload={
                "patient_id": "PAT-1001",
                "service_id": "SRV-CAR",
                "location_id": "LOC-MAIN",
                "appointment_date": "2026-12-24",
                "start_time": "10:00",
                "prior_appointments": 5,
                "prior_no_shows": 3,
            },
        )
        assert code == 201
        appt_id = str(created["appointment_id"])

        # 2. Run AI assessment (TC-35: labeled AI Advisory)
        code, assessed = _http_json(
            f"{base}/api/assess", method="POST", payload={"appointment_id": appt_id}
        )
        assert code == 200
        assert assessed["source_label"] == "AI Advisory"
        pred_id = str(assessed["prediction_id"])

        # 3. Review actions: Accept, Edit, Reject (TC-37)
        for dec in ("ACCEPT", "EDIT", "REJECT"):
            c_rev, d_rev = _http_json(
                f"{base}/api/review",
                method="POST",
                headers={"X-Bahmni-Role": "supervisor"},
                payload={
                    "prediction_id": pred_id,
                    "decision": dec,
                    "corrected_action": "SMS_REMINDER",
                    "rationale": f"Test {dec}",
                },
            )
            assert c_rev == 200
            assert d_rev["decision"] == dec

        # Rejected result must not remain active recommendation
        final_pred = app.repo.get_prediction(pred_id)
        assert final_pred is not None and final_pred.review_status == "REJECTED"

        # 4. Simulated outage fallback (TC-36)
        c_fail, d_fail = _http_json(
            f"{base}/api/assess",
            method="POST",
            payload={"appointment_id": appt_id, "simulate": "outage"},
        )
        assert c_fail == 200
        assert d_fail["review_status"] == "FALLBACK"
        assert d_fail["source_label"] == "Deterministic Rules"
    finally:
        server.shutdown()


def test_tc31_response_time_target(app: BahmniApplication) -> None:
    """TC-31 (NF, REQ-17): 95% of 40 local AI scoring requests finish within 500 ms."""
    app.worker.swap_provider(LogisticRegressionModel(seed=42))
    latencies: list[float] = []
    for _ in range(40):
        res = app.worker.assess_appointment("APT-2026-0001", force_reassess=True)
        logs = app.repo.list_inference_logs()
        latencies.append(logs[0].latency_ms)
        assert res.prediction.prediction_id
    latencies.sort()
    p95 = latencies[int(0.95 * (len(latencies) - 1))]
    assert p95 <= 500.0


def test_tc32_concurrent_requests_no_duplicate_idempotency(app: BahmniApplication) -> None:
    """TC-32 (NF, REQ-17): 12 concurrent assessments for distinct bookings succeed without errors."""
    app.worker.swap_provider(LogisticRegressionModel(seed=42))
    appt_ids = [
        app.booking_service.create_appointment(
            {
                "patient_id": "PAT-1002",
                "service_id": "SRV-GEN",
                "location_id": "LOC-CITY",
                "appointment_date": "2026-12-26",
                "start_time": f"{9 + (i % 6):02d}:00",
            }
        ).appointment_id
        for i in range(12)
    ]

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(app.worker.assess_appointment, appt_ids))

    pred_ids = {r.prediction.prediction_id for r in results}
    assert len(pred_ids) == 12


def test_tc33_no_secrets_in_repository() -> None:
    """TC-33 (NF, REQ-18): Scan source and config files for hardcoded API keys or secrets."""
    secret_patterns = [
        re.compile(r"sk-[A-Za-z0-9]{20,}"),
        re.compile(r"AIza[0-9A-Za-z\-_]{30,}"),
        re.compile(r"(api_key|password|secret)\s*=\s*['\"][^'\"]{8,}['\"]", re.IGNORECASE),
    ]
    scan_roots = [PROJECT_ROOT / "src", PROJECT_ROOT / "config", PROJECT_ROOT / "eval"]
    for root in scan_roots:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".yaml", ".yml", ".html"}:
                text = path.read_text(encoding="utf-8")
                for pat in secret_patterns:
                    assert not pat.search(text), f"Potential secret found in {path}"


def test_tc34_access_control_enforced(app: BahmniApplication) -> None:
    """TC-34 (NF, REQ-18): Readonly/unauthorized roles are denied monitoring and review override."""
    server, base = _start_test_server(app)
    try:
        code, data = _http_json(f"{base}/api/monitoring?role=readonly")
        assert code == 403
        assert "denied" in str(data["error"]).lower()

        code2, data2 = _http_json(
            f"{base}/api/monitoring", headers={"X-Bahmni-Role": "admin"}
        )
        assert code2 == 200
        assert "total_predictions" in data2

        logs = app.repo.list_inference_logs()
        assert any(log.outcome == "ACCESS_DENIED" for log in logs)
    finally:
        server.shutdown()
