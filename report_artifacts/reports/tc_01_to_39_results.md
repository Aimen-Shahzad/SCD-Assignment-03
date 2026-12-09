# Test Case Suite Results (`TC-01` to `TC-39`)

**Command Executed:** `.venv/bin/pytest --cov=bahmni_assistant --cov-report=term-missing --cov-report=json:report_artifacts/reports/coverage.json --junitxml=report_artifacts/reports/junit_results.xml`  
**Log File:** `report_artifacts/logs/pytest_full_run.log`  
**Observed Result:** **39 passed in 8.57s** (0 failed, 0 skipped), **85.39% statement coverage** across `src/bahmni_assistant` (1239 statements, 181 missed).

---

## Execution Summary by Group (Assignment 3 Section 7)

| Group | Total | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|
| A: Input validation | 5 | 5 | 0 | 0 | 0 |
| B: Business rules | 3 | 3 | 0 | 0 | 0 |
| C: AI component and adapter | 6 | 6 | 0 | 0 | 0 |
| D: Integration and data | 5 | 5 | 0 | 0 | 0 |
| E: Failure injection | 6 | 6 | 0 | 0 | 0 |
| F: AI-specific behavior | 5 | 5 | 0 | 0 | 0 |
| G: Non-functional and security | 4 | 4 | 0 | 0 | 0 |
| H: User interface | 3 | 3 | 0 | 0 | 0 |
| I: Evaluation harness | 2 | 2 | 0 | 0 | 0 |
| **Total** | **39** | **39** | **0** | **0** | **0** |

*(Additional non-numbered regression tests also executed & passed in the same 39-item pytest collection: `test_booking_time_format_validation` and `test_audit_failure_during_abstention_fails_closed`, while multi-case tests like `TC-02` parametrized x3 and paired tests `TC-15/35/36/37` & `TC-38/39` verify all 39 IDs.)*

---

## Detailed Trace of `TC-01` – `TC-39`

| ID | Type | Req ID (A1 Ref) | Test Function | Real Observed Result | Status |
|---|---|---|---|---|---|
| TC-01 | UT | REQ-01 (FR-02) | `test_tc01_valid_input_accepted` | `ValidationOutcome.valid=True`, `appointment_id="APT-TEST-001"` | Pass |
| TC-02 | UT | REQ-01 (FR-02) | `test_tc02_missing_required_field_rejected` | `ValidationError` raised naming missing field (`appointment_id`, `service_name`, `lead_time_days`) | Pass |
| TC-03 | UT | REQ-01 (FR-02) | `test_tc03_wrong_data_type_rejected` | `ValidationError(error_code="TYPE_ERROR")` raised cleanly for `"fourteen_days"` | Pass |
| TC-04 | UT | REQ-01 (FR-02) | `test_tc04_out_of_range_and_boundaries` | `-1` and `366` rejected (`OUT_OF_RANGE`); `0` and `365` accepted | Pass |
| TC-05 | UT | REQ-02 (AIR-02) | `test_tc05_unsafe_or_oversized_input_sanitized` | `<script>` and `;` stripped; length `>120` rejected (`OVERSIZED_INPUT`) | Pass |
| TC-06 | UT | REQ-03 (FR-04) | `test_tc06_deterministic_rules_repeatable` | 10 runs on `RulesOnlyBaseline` produced 1 unique output tuple | Pass |
| TC-07 | IT | REQ-03 (FR-04) | `test_tc07_rule_violating_ai_output_blocked` | `prob=1.75` blocked; `FALLBACK` (`Deterministic Rules`) logged as `FALLBACK_TRIGGERED` | Pass |
| TC-08 | IT | REQ-04 (FR-01) | `test_tc08_core_workflow_runs_with_ai_off` | With `ai_enabled=False`, booking committed (`Scheduled`), `rules-baseline-v1.0.0` used | Pass |
| TC-09 | UT | REQ-05 (Q1b) | `test_tc09_adapter_returns_standard_result_object` | `StandardPredictionResult` returned valid probability, confidence, `model_version`, `latency_ms` | Pass |
| TC-10 | IT | REQ-06 (Q1b) | `test_tc10_provider_swapped_by_config_only` | Switching `config.provider` changed `model_version_ref` from `logreg-v1.0.0` to `gbt-v1.0.0` | Pass |
| TC-11 | UT | REQ-05 (FR-06) | `test_tc11_malformed_model_response_handled` | `NaN` probability and `None` payload raised `ValidationError` cleanly | Pass |
| TC-12 | IT | REQ-07 (FR-03) | `test_tc12_high_confidence_auto_accepted` | At `confidence=0.80` (`threshold+0.05`), `review_status="AUTO_ACCEPTED"` | Pass |
| TC-13 | IT | REQ-07 (AIR-03) | `test_tc13_low_confidence_goes_to_human_review` | At `confidence=0.70` (`threshold-0.05`), `review_status="PENDING_REVIEW"`, 0 outreach actions | Pass |
| TC-14 | IT | REQ-08 (FR-06) | `test_tc14_timeout_triggers_fallback_quickly` | After D-01 fix: `1.2s` slow mock aborted at `0.10s` timeout in `0.14s` total; `FALLBACK` & `TIMEOUT` logged | Pass |
| TC-15 | ST | REQ-09 (FR-01) | `test_tc15_and_tc35_to_tc37_end_to_end_ui_and_api` | `POST /api/appointments` (`201`) -> `POST /api/assess` (`200`, `AI Advisory`) -> UI screens verified | Pass |
| TC-16 | IT | REQ-10 (FR-05) | `test_tc16_ai_result_stored_with_metadata` | SQLite `ai_predictions` stored `appointment_ref`, `logreg-v1.0.0`, `confidence`, `scored_at` | Pass |
| TC-17 | IT | REQ-11 (AIR-02) | `test_tc17_logging_complete_and_pii_safe` | `AIInferenceLog` JSONL recorded metadata; patient name `Amina Tariq` & phone absent | Pass |
| TC-18 | IT | REQ-12 (AIR-03) | `test_tc18_human_review_saved_as_feedback` | `ACCEPT` created `OutreachAction`; `EDIT` updated action to `NORMAL_HANDLING` in DB | Pass |
| TC-19 | IT | REQ-04 (FR-04) | `test_tc19_existing_records_unchanged_by_ai` | `Appointment` snapshot `before == after` even with `prob=0.95` | Pass |
| TC-20 | FI | REQ-13 (FR-06) | `test_tc20_model_or_api_unavailable` | `ProviderError("PROVIDER_UNAVAILABLE")` triggered `FALLBACK`; booking stayed `Scheduled` | Pass |
| TC-21 | FI | REQ-13 (NFR-01) | `test_tc21_slow_response_exceeds_target_latency` | `0.30s` mock with `0.08s` timeout fell back to rules and logged `error_code="TIMEOUT"` | Pass |
| TC-22 | FI | REQ-01 (FR-02) | `test_tc22_partial_data_reaches_service_directly` | `assess_raw_features` rejected partial dict at second boundary; `VALIDATION_REJECTED` logged | Pass |
| TC-23 | FI | REQ-03 (FR-04) | `test_tc23_output_violates_business_rule` | Invalid tier `"AUTO_CANCEL_PATIENT"` blocked; `FALLBACK` used; `booking_mutation_permitted=False` | Pass |
| TC-24 | FI | REQ-14 (AIR-02) | `test_tc24_sensitive_data_stripped_before_external_call` | `PrivacyEgressGateway` stripped `full_name`, `phone_number`, `email` before outbound payload | Pass |
| TC-25 | FI | REQ-13 (AIR-02) | `test_tc25_invalid_api_credentials_handled_without_leak` | Bad key triggered `FALLBACK` & `AUTH_ERROR`; secret token absent from JSONL log | Pass |
| TC-26 | AI | REQ-15 (AIR-01) | `test_tc26_consistency_across_repeated_runs` | 10 repeated `LogisticRegressionModel` runs gave spread `<= 1e-6` (1 unique probability) | Pass |
| TC-27 | AI | REQ-15 (AIR-01) | `test_tc27_sensitivity_to_small_input_changes` | Note spacing/casing change produced `0.0` probability delta and identical `risk_tier` | Pass |
| TC-28 | AI | REQ-15 (AIR-01) | `test_tc28_boundary_and_rare_inputs` | `lead_time=365`, `age=92`, `Oncology`/`Rural Outreach` succeeded with `confidence < 0.75` | Pass |
| TC-29 | AI | REQ-07 (AIR-03) | `test_tc29_confidence_exactly_at_threshold` | At `confidence == 0.75`, 3 runs consistently produced `AUTO_ACCEPTED` (`>=` rule) | Pass |
| TC-30 | AI | REQ-16 (AIR-01) | `test_tc30_insufficient_data_abstains_safely` | `prior_appointments=0` returned `ABSTAINED`, `ABSTAIN_INSUFFICIENT_DATA`, `risk_tier="unknown"` | Pass |
| TC-31 | NF | REQ-17 (NFR-01) | `test_tc31_response_time_target` | 40 local `LogisticRegressionModel` requests finished with `p95 <= 500.0 ms` | Pass |
| TC-32 | NF | REQ-17 (NFR-02) | `test_tc32_concurrent_requests_no_duplicate_idempotency` | 12 concurrent bookings via 6 threads produced 12 unique `prediction_id`s | Pass |
| TC-33 | NF | REQ-18 (AIR-02) | `test_tc33_no_secrets_in_repository` | Regex scan across `src/`, `config/`, `eval/` found 0 hardcoded secrets | Pass |
| TC-34 | NF | REQ-18 (FR-03) | `test_tc34_access_control_enforced` | `readonly` got HTTP `403` (logged `ACCESS_DENIED`); `admin` got HTTP `200` | Pass |
| TC-35 | ST | REQ-19 (A2 Q4) | `test_tc15_and_tc35_to_tc37_end_to_end_ui_and_api` | UI HTML + API returned explicit `source_label="AI Advisory"` vs `"Deterministic Rules"` | Pass |
| TC-36 | ST | REQ-19 (FR-06) | `test_tc15_and_tc35_to_tc37_end_to_end_ui_and_api` | Outage simulation returned `FALLBACK`, `Deterministic Rules`, and `AI Unavailable` screen | Pass |
| TC-37 | ST | REQ-19 (AIR-03) | `test_tc15_and_tc35_to_tc37_end_to_end_ui_and_api` | `ACCEPT`, `EDIT`, and `REJECT` persisted; `REJECT` left `review_status="REJECTED"` | Pass |
| TC-38 | IT | REQ-20 (NFR-03) | `test_tc38_and_tc39_evaluation_reproducible` | Baseline & GBT both produced JSON metrics + CSV on `n=600` seeded dataset | Pass |
| TC-39 | IT | REQ-20 (NFR-03) | `test_tc38_and_tc39_evaluation_reproducible` | Two runs with `seed=42` produced identical AUROC values | Pass |
