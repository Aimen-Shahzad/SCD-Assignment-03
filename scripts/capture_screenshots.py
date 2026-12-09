"""Captures real live UI screenshots (Chrome headless) and terminal log screenshots."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SHOT_DIR = PROJECT_ROOT / "report_artifacts" / "screenshots"


def _post_json(url: str, payload: dict[str, object], role: str = "supervisor") -> dict[str, object]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", "X-Bahmni-Role": role},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _chrome_shot(url: str, out_path: Path, width: int = 1440, height: int = 900) -> None:
    cmd = [
        CHROME_BIN,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--virtual-time-budget=2500",
        f"--window-size={width},{height}",
        f"--screenshot={out_path}",
        url,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _render_terminal_png(title: str, lines: list[str], out_path: Path) -> None:
    font = ImageFont.load_default()
    line_h = 18
    pad = 24
    width = 1280
    height = max(420, pad * 2 + 36 + line_h * len(lines))
    img = Image.new("RGB", (width, height), (18, 24, 33))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(0, 0), (width, 36)], fill=(28, 38, 52))
    draw.text((16, 11), title, fill=(226, 232, 240), font=font)
    y = 48
    for line in lines:
        color = (226, 232, 240)
        if "PASSED" in line or "All checks passed" in line or "TOTAL" in line:
            color = (110, 231, 183)
        elif "FAILED" in line or "Error" in line or "AssertionError" in line:
            color = (252, 165, 165)
        elif line.startswith("==="):
            color = (147, 197, 253)
        draw.text((pad, y), line[:155], fill=color, font=font)
        y += line_h
    img.save(out_path)


def capture_ui_screenshots() -> None:
    if str(SRC_DIR) not in sys.path:
        sys.path.insert(0, str(SRC_DIR))
    from bahmni_assistant.config import load_app_config
    from bahmni_assistant.web.app import BahmniApplication, make_handler

    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_app_config()
    db_file = PROJECT_ROOT / "report_artifacts" / "logs" / "screenshot_demo.db"
    log_file = PROJECT_ROOT / "report_artifacts" / "logs" / "screenshot_demo.jsonl"
    db_file.unlink(missing_ok=True)
    log_file.unlink(missing_ok=True)
    cfg.database_path = str(db_file)
    cfg.audit_log_path = str(log_file)
    cfg.provider = "logistic_regression"

    app = BahmniApplication(config=cfg)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.2)

    try:
        # 1. Run real operations via API so UI screens show live persisted state
        pred1 = _post_json(f"{base}/api/assess", {"appointment_id": "APT-2026-0001"})
        _post_json(f"{base}/api/assess", {"appointment_id": "APT-2026-0002"})
        _post_json(
            f"{base}/api/review",
            {
                "prediction_id": pred1["prediction_id"],
                "reviewer_id": "PRV-SUP1",
                "decision": "ACCEPT",
                "rationale": "Confirmed outreach via staff review",
            },
            role="supervisor",
        )
        # Capture normal AI screens first
        _chrome_shot(f"{base}/?screen=summary", SHOT_DIR / "ui_01_appointment_summary.png")
        _chrome_shot(f"{base}/?screen=queue", SHOT_DIR / "ui_02_attendance_risk_queue.png")
        _chrome_shot(
            f"{base}/?screen=detail&appt=APT-2026-0001",
            SHOT_DIR / "ui_03_risk_detail_desktop.png",
            1440,
            900,
        )
        _chrome_shot(
            f"{base}/?screen=detail&appt=APT-2026-0001",
            SHOT_DIR / "ui_04_risk_detail_mobile.png",
            430,
            900,
        )
        _chrome_shot(
            f"{base}/?screen=review&appt=APT-2026-0001&role=supervisor",
            SHOT_DIR / "ui_05_human_review.png",
        )
        _chrome_shot(f"{base}/?screen=feedback", SHOT_DIR / "ui_06_feedback_and_outreach.png")
        _chrome_shot(
            f"{base}/?screen=monitoring&role=admin",
            SHOT_DIR / "ui_07_model_monitoring_admin.png",
        )
        _chrome_shot(
            f"{base}/?screen=monitoring&role=readonly",
            SHOT_DIR / "ui_08_model_monitoring_rbac_denied.png",
        )

        # Trigger real fallback & abstention states for screenshots 09 and 10
        _post_json(
            f"{base}/api/assess", {"appointment_id": "APT-2026-0002", "simulate": "outage"}
        )
        _chrome_shot(
            f"{base}/?screen=unavailable", SHOT_DIR / "ui_09_ai_unavailable_fallback.png"
        )
        _post_json(
            f"{base}/api/assess",
            {"appointment_id": "APT-2026-0003", "simulate": "missing_data"},
        )
        _chrome_shot(
            f"{base}/?screen=insufficient", SHOT_DIR / "ui_10_insufficient_data_abstention.png"
        )
    finally:
        server.shutdown()


def capture_terminal_screenshots() -> None:
    logs_dir = PROJECT_ROOT / "report_artifacts" / "logs"
    reps_dir = PROJECT_ROOT / "report_artifacts" / "reports"

    pytest_lines = (logs_dir / "pytest_full_run.log").read_text(encoding="utf-8").splitlines()
    _render_terminal_png(
        "pytest --cov=bahmni_assistant (39/39 Passed, 85.39% Coverage)",
        pytest_lines[-42:],
        SHOT_DIR / "term_01_pytest_coverage.png",
    )

    fi_lines = [
        line
        for line in pytest_lines
        if ("failure_injection" in line or "ai_specific" in line or "passed in" in line)
    ]
    before_lines = (
        (logs_dir / "initial_test_run_before_fixes.log")
        .read_text(encoding="utf-8")
        .splitlines()[-12:]
    )
    _render_terminal_png(
        "Failure Injection & AI-Specific Tests (After Defect Fixes vs Initial Run)",
        ["=== Initial Run Before Defect Fixes (3 Failed) ==="]
        + before_lines
        + ["", "=== Retest After D-01, D-02, D-03 Fixes ==="]
        + fi_lines,
        SHOT_DIR / "term_02_failure_injection_and_defects.png",
    )

    eval_lines = (logs_dir / "evaluation_run.log").read_text(encoding="utf-8").splitlines()
    ruff_lines = (reps_dir / "ruff_lint_report.txt").read_text(encoding="utf-8").splitlines()
    condensed_eval = [
        "=== Ruff Linter & Formatter ===",
        *ruff_lines,
        "",
        "=== Reproducible Evaluation (seed=42, n=2400, test=480) ===",
        *eval_lines[-26:],
    ]
    _render_terminal_png(
        "Lint Report & Fixed-Seed Baseline vs AI Evaluation",
        condensed_eval,
        SHOT_DIR / "term_03_evaluation_and_lint.png",
    )


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in {"all", "ui"}:
        capture_ui_screenshots()
    if mode in {"all", "term"}:
        if Image is None:
            raise RuntimeError("Pillow is required for terminal PNG rendering.")
        capture_terminal_screenshots()
    print("Captured screenshots:", sorted(p.name for p in SHOT_DIR.glob("*.png")))
