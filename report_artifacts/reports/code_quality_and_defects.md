# Software Construction Quality Analysis & Defect Log (Q2 & Q3(b))

## Q2(a) Coding Standard & Linter/Formatter Verification

- **Standard Followed:** Python PEP 8 naming (`snake_case` functions/modules, `PascalCase` classes, `UPPER_CASE` constants), strict type annotations (`from __future__ import annotations`), 100-character line limit, sorted imports (`I001`), concise docstrings on modules/classes/methods, and structured domain exceptions (`ValidationError`, `ProviderError`, `AuditWriteError`, `AccessDeniedError`).
- **Tool:** `ruff==0.17.6` (`pyproject.toml` selects `E, F, I, W, B, UP`).
- **Before Cleanup (`report_artifacts/reports/ruff_before_cleanup.txt`):** `19` errors (`16` `E501` line-length violations, `2` `I001` unsorted imports, `1` `F401` unused import `pathlib.Path` in `tests/system/test_system_and_security.py`).
- **After Cleanup (`report_artifacts/reports/ruff_lint_report.txt`):** `ruff check` -> `All checks passed!`; `ruff format --check` -> `30 files already formatted`.

---

## Q2(b) Re-Evaluated Modularity, Readability, Maintainability, Cohesion & Coupling

Measured via AST analysis (`report_artifacts/reports/module_metrics.json`):

| Dimension | Module / File | Measured Evidence | Effect on Maintenance |
|---|---|---|---|
| **Modularity** | `adapters/ai_provider.py` + `rules_baseline.py` + `ml_models.py` + `external_provider.py` | 4 interchangeable implementations behind 1 abstract `PredictionService` (`27` LOC); zero DB/UI imports | Model or provider swaps require config change only (`TC-10`) |
| **Readability** | All `src/bahmni_assistant/` modules | Formatted to 100-col limit (`ruff`), docstrings on all classes/public methods, `0` lint warnings | Fast onboarding and clear code review diffs |
| **Maintainability** | `config.py` (`172` LOC), `policy/safety_policy.py` (`137` LOC) | Business thresholds & provider selection externalized into `config/app_config.yaml` and `config/policy_v1.yaml` | Threshold/policy updates require no code changes |
| **Cohesion** | `domain/validation.py` (`278` LOC, `8` functions) & `adapters/feature_adapter.py` (`51` LOC, `1` function) | Single responsibility per module: schema/sanitization vs. pseudonymous feature extraction | Independent unit testing without HTTP or ML runtime |
| **Coupling** | `services/booking_service.py` (`72` LOC) vs. `services/worker.py` (`389` LOC) | `booking_service.py` fan-out = `["domain", "storage"]` (0 imports from `adapters/`, `policy/`, or ML) | Booking workflow stays operational even if AI modules are deleted/disabled |

### Refactoring Example (Before vs. After — Commit `a513ee9`)

- **Problem Before:** `RiskAssessmentWorker._assess_validated_outcome` duplicated prediction construction, `self._repo.save_prediction(pred)`, and `self._audit.log_event(...)` across two branches (abstention vs. scored/fallback), and omitted `try...except AuditWriteError` in the abstention branch.
- **After Refactoring (`src/bahmni_assistant/services/worker.py`):** Extracted `_persist_prediction_and_audit(...)` so both abstention and scoring/fallback share one fail-closed persistence/audit path (~30 lines of duplicate code removed, uniform `AUDIT_FAILED_SUPPRESSED` guarantee).

---

## Q3(b) Real Defects Found, Fixed & Retested

Initial failing run recorded in `report_artifacts/logs/initial_test_run_before_fixes.log` (`3 failed, 36 passed in 8.90s`).

| Defect ID | Failed Test | Description & Root Cause | Fix & Git Commit | Retest Result |
|---|---|---|---|---|
| **D-01** | `test_tc14_timeout_triggers_fallback_quickly` | Worker blocked for `1.22s` (exceeding `<0.50s` requirement) when AI mock delayed `1.2s` under `0.10s` timeout. Root cause: `with ThreadPoolExecutor() as pool:` implicitly calls `pool.shutdown(wait=True)` on block exit, waiting for the slow thread even after `TimeoutError`. | Replaced `with` block with explicit `future.cancel()` + `pool.shutdown(wait=False, cancel_futures=True)` in `finally` (`src/bahmni_assistant/services/worker.py`). Commit **`4fad1ce`**. | **Pass** (`0.14s` in isolated retest; `39 passed` in full suite) |
| **D-02** | `test_booking_time_format_validation` | `validate_booking_request` accepted invalid `start_time="25:99"` and arbitrary dates without raising `ValidationError`, causing downstream `ValueError` inside `BookingService`. | Added `datetime.strptime(..., "%Y-%m-%d")` and `datetime.strptime(..., "%H:%M")` checks raising structured `ValidationError(..., "INVALID_FORMAT")` (`src/bahmni_assistant/domain/validation.py`). Commit **`64fe8b9`**. | **Pass** (`11/11` unit tests pass in `0.06s`) |
| **D-03** | `test_audit_failure_during_abstention_fails_closed` | Simulated `AuditWriteError` during insufficient-data abstention (`APT-2026-0003`) raised an uncaught exception instead of failing closed. | Extracted shared `_persist_prediction_and_audit(...)` handling `AuditWriteError` uniformly across abstention and scoring branches (`src/bahmni_assistant/services/worker.py`). Commit **`a513ee9`**. | **Pass** (`7/7` failure injection tests pass in `0.19s`) |
