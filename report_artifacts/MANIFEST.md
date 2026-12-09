# `report_artifacts/` Evidence Manifest (CSE325 Assignment 03)

Every file below was generated from real execution of this repository (`SCD-Assignment-03`) with zero fabricated metrics, test outputs, or logs.

---

## 1. Screenshots (`report_artifacts/screenshots/`)

| File | Description | Supports Assignment 3 Section |
|---|---|---|
| `ui_01_appointment_summary.png` | Live Chrome UI render of existing Bahmni `Appointment Summary` & boundary guarantee | **Q1(c)** Integration & **Q3(d)/Q6** |
| `ui_02_attendance_risk_queue.png` | Live `Attendance Risk Queue` showing AI vs. Rules source badges & review status | **Q1(b), Q1(c), Q3(b) TC-35** |
| `ui_03_risk_detail_desktop.png` | Desktop (1440×900) `Risk Detail` separating purple AI Advisory card (`54.9%`, separate `63.9%` confidence) from teal Deterministic Rules card | **Q1(b), Q1(c), Q3(d) TC-35** |
| `ui_04_risk_detail_mobile.png` | Responsive mobile (430×900) `Risk Detail` layout matching Assignment 2 Fig 7.1 | **Q1(c)** & Assignment 2 continuity |
| `ui_05_human_review.png` | `Human Review` screen with `ACCEPT` / `EDIT` / `REJECT` / `REGENERATE` and mandatory rationale | **Q1(b), Q3(b) TC-18/TC-37** |
| `ui_06_feedback_and_outreach.png` | `Feedback & Outreach Audit` showing persisted `ReviewDecision` and `OutreachAction` | **Q1(c), Q3(b) TC-18** |
| `ui_07_model_monitoring_admin.png` | `Model Monitoring (Restricted)` accessed as `admin`, displaying observed p95 latency & PII-free `AIInferenceLog` | **Q1(c), Q3(b) TC-17/TC-34** |
| `ui_08_model_monitoring_rbac_denied.png` | `Model Monitoring (Restricted)` accessed as `readonly`, displaying HTTP `403 Access Denied` | **Q3(b) TC-34 (RBAC)** |
| `ui_09_ai_unavailable_fallback.png` | `AI Unavailable` fallback screen after simulated provider outage preserving standard scheduling | **Q1(b), Q3(c) TC-20/TC-36** |
| `ui_10_insufficient_data_abstention.png` | `Insufficient Data` abstention screen triggered by stale/missing history | **Q1(b), Q3(d) TC-30** |
| `term_01_pytest_coverage.png` | Terminal capture of full `pytest --cov=bahmni_assistant` (`39 passed in 9.00s`, `85.39%` coverage) | **Q3(b) Executed tests & coverage** |
| `term_02_failure_injection_and_defects.png` | Terminal capture comparing initial `3 failed` defect run vs. `39 passed` retest after `D-01`, `D-02`, `D-03` fixes | **Q3(b) Defects & Q3(c) Failure injection** |
| `term_03_evaluation_and_lint.png` | Terminal capture of `ruff` clean check + fixed-seed (`seed=42`) baseline vs. AI evaluation | **Q2(a) Linter & Q4(a)–(b) Evaluation** |

---

## 2. Execution & Failure Logs (`report_artifacts/logs/`)

| File | Description | Supports Assignment 3 Section |
|---|---|---|
| `initial_test_run_before_fixes.log` | Verbatim `pytest` log before fixing defects (`3 failed, 36 passed in 8.90s`) | **Q3(b) Defect discovery** |
| `pytest_full_run.log` | Verbatim post-fix `pytest` + `pytest-cov` run (`39 passed in 9.00s`, `85.39%` total coverage) | **Q3(b), Q3(c), Q3(d), Q5(a)** |
| `e2e_live_operation.log` | Complete live operation trace (`BookingService` -> `RiskAssessmentWorker` -> `AuditLogger` -> `ReviewService` -> `MonitoringService`) | **Q1(c) Complete real operation** |
| `ai_inference_live.jsonl` | Real PII-free `AIInferenceLog` JSONL output from the live operation | **Q1(c) & Q3(b) TC-17** |
| `screenshot_demo.jsonl` | Real PII-free `AIInferenceLog` JSONL recorded during live UI screenshot capture (includes `AI_SCORED`, `FALLBACK_TRIGGERED`, `ABSTAINED`, `ACCESS_DENIED`) | **Q1(c), Q3(c), Q3(d)** |
| `evaluation_run.log` | Verbatim stdout of `eval/run_evaluation.py` (`seed=42`, `n=2400`) | **Q4(a)–(b)** |

---

## 3. Reports & Metrics (`report_artifacts/reports/`)

| File | Description | Supports Assignment 3 Section |
|---|---|---|
| `ruff_before_cleanup.txt` | Initial `ruff check` report (`19` style/import issues before cleanup) | **Q2(a)** |
| `ruff_lint_report.txt` | Final `ruff check` (`All checks passed!`) and `ruff format --check` (`30 files already formatted`) | **Q2(a)** |
| `module_metrics.json` | AST-measured LOC, class/function counts, and package fan-out per module | **Q2(b) Cohesion & coupling** |
| `code_quality_and_defects.md` | Q2(a)–(b) quality table, `_persist_prediction_and_audit` refactoring notes, and Defect Log (`D-01` `4fad1ce`, `D-02` `64fe8b9`, `D-03` `a513ee9`) | **Q2(a), Q2(b), Q3(b)** |
| `tc_01_to_39_results.md` | Full `TC-01` to `TC-39` table with real observed outputs, `REQ-xx` / A1 traceability, and summary counts | **Q3(a), Q3(b), Q3(c), Q3(d), Q5(a)** |
| `coverage.json` | Machine-readable statement coverage (`85.39%` overall: `1239` statements, `181` missed) | **Q3(b)** |
| `junit_results.xml` | JUnit XML report of all 39 executed test cases | **Q3(b)** |
| `evaluation_results.json` | Complete Baseline vs. Logistic Regression vs. GBT metrics (`overall`, `common_cases`, `rare_cases`, `latency_ms`, `peak_memory_kb`, `nfr03_gate_check`, `reliability`, `error_analysis_top_cases`) | **Q4(a), Q4(b), Q4(c), Q4(d)** |
| `evaluation_cases.csv` | Case-by-case predictions (`n=480` test rows) for Rules, LogReg, and GBT | **Q4(b), Q4(c)** |
| `evaluation_and_error_analysis.md` | Formatted Q4(a)–(d) analysis explaining the honest negative `NFR-03` gate result (`+0.0131` / `+0.0112 < 0.03`) and hybrid/fallback recommendation | **Q4(a)–(d)** |

---

## 4. Remaining Manual / Live Steps Needed Outside This Local Prototype

1. **Remote Git Hosting & Individual Report Writing (Q1(a), Q2(c), Q5, Q6):**
   - Push the local git repository (`main` branch, containing commits from both `Aimen Shahzad (FA23-BSE-111)` and `Saad Iqbal (FA23-BSE-114)`) to GitHub/GitLab so the Word/PDF submission includes the public repository URL.
   - Populate the final MS Word submission (`SCD_Assignment_03`) with cover page, headers/footers, Q2(c) prompt/audit log, Q5(a) actual-vs-PERT effort table, and Q6 individual defense notes.
2. **Real Hospital Data & Live Bahmni/OpenMRS Integration (Pre-Deployment Proposal):**
   - Current evaluation uses seeded synthetic Bahmni-shaped data (`data/synthetic_appointments.py`); obtaining institutional approval and running `eval/run_evaluation.py` against de-identified historical Bahmni Mart / OpenMRS records is still required before any clinical pilot.
   - Integration with a live Bahmni OpenMRS Java (`openmrs-module-appointments`) Docker deployment and live external HTTP model endpoint (by setting `BAHMNI_EXTERNAL_ENDPOINT` and `BAHMNI_EXTERNAL_API_KEY` in `.env`) remains to be tested in a staging environment.
