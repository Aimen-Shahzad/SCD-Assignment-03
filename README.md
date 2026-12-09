# Bahmni Smart Appointment Attendance Assistant (CSE325 Assignment 03)

**Authors:** Aimen Shahzad (`FA23-BSE-111`), Saad Iqbal (`FA23-BSE-114`)  
**Course:** CSE325 — Software Construction and Development  
**Case Study:** Bahmni Open-Source Hospital Management System (Appointment Scheduling Extension)

---

## Architecture & Scope Boundary

This prototype implements the Assignment 1 & Assignment 2 design as a faithful, reproducible local simulation:

- **Existing Authoritative Scheduling (`BookingService`)**: Remains unchanged in data structure and independent of AI availability. Appointments commit before any optional risk assessment runs.
- **Swappable AI Component (`PredictionService`)**: Abstract interface in `src/bahmni_assistant/adapters/ai_provider.py` supporting configuration-only swapping (`config/app_config.yaml` or `BAHMNI_AI_PROVIDER`) across:
  - `rules_only` (`RulesOnlyBaseline`)
  - `logistic_regression` (`LogisticRegressionModel`)
  - `gradient_boosted_tree` (`GradientBoostedTreeModel`)
  - `external_http` (`ExternalHTTPProvider` reading credentials strictly from environment variables and stripping PII via `PrivacyEgressGateway`)
- **Deterministic Business Rules & Validation (`validation.py`, `SafetyPolicy`)**: Input sanitization, range/type checks, output bounds validation, abstention on insufficient/stale data, human-review gating (`confidence < 0.75` or `high` risk), and strict prohibition of automated cancellation or booking mutation.
- **Data Access & PII-Safe Logging (`BahmniRepository`, `AuditLogger`)**: Persists the 8 existing and 7 proposed entities from Assignment 2 in SQLite and writes PII-redacted `AIInferenceLog` records (`request_id`, `output_summary`, `confidence`, `latency_ms`, `model_version`) to `logs/ai_inference.jsonl`.

---

## Folder Structure

```text
├── config/
│   ├── app_config.yaml          # Active AI provider, timeouts, circuit breaker, log/DB paths
│   └── policy_v1.yaml           # Deterministic SafetyPolicy thresholds & rules
├── data/
│   └── synthetic_appointments.py # Fixed-seed Bahmni-shaped dataset generator (common + rare cases)
├── design/
│   ├── Bahmni_Attendance_Risk_Prototype.html # Standalone clickable Assignment 2 UI prototype
│   └── DESIGN_VERIFICATION.md   # Assignment 1/2/3 consistency verification summary
├── eval/
│   └── run_evaluation.py        # Reproducible Baseline vs. LR vs. GBT evaluation script
├── scripts/
│   ├── run_all_checks.sh        # Runs ruff, pytest + coverage, and evaluation
│   ├── run_live_operation.py    # Executes one complete end-to-end operation trace
│   └── capture_screenshots.py   # Captures real UI & terminal screenshots
├── src/bahmni_assistant/
│   ├── adapters/                # FeatureAdapter, PredictionService, Rules, LR, GBT, ExternalHTTP
│   ├── domain/                  # Assignment 2 entities + deterministic I/O validation
│   ├── policy/                  # SafetyPolicy deterministic rules & abstention
│   ├── services/                # BookingService, RiskAssessmentWorker, ReviewService, MonitoringService
│   ├── storage/                 # SQLite repository & PII-safe AuditLogger
│   └── web/                     # Local HTTP server & Assignment 2 UI screens
├── tests/                       # unit, integration, failure_injection, ai_specific, system (TC-01..TC-39)
├── .env.example                 # Environment variable template (no committed secrets)
├── .gitignore                   # Excludes local artifacts, .env, .venv, PDFs, and assignment docs
├── pyproject.toml               # Ruff, pytest, and coverage configuration
└── requirements.txt             # Exact pinned dependencies
```

---

## Setup & Run Instructions

1. **Create and activate virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Optional environment configuration:**
   ```bash
   cp .env.example .env
   ```

3. **Run the interactive web prototype (all Assignment 2 screens):**
   ```bash
   PYTHONPATH=src .venv/bin/python -m bahmni_assistant.web.app 8080
   ```
   Open `http://127.0.0.1:8080` in a browser.

4. **Run linting, full test suite (TC-01 to TC-39), coverage, and evaluation:**
   ```bash
   .venv/bin/ruff check src tests eval scripts
   .venv/bin/pytest --cov=bahmni_assistant --cov-report=term-missing
   .venv/bin/python eval/run_evaluation.py
   ```
