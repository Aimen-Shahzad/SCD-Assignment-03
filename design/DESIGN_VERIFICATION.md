# Assignment 2 Design Verification Against Assignments 1, 2 & 3

**Reviewed Source:** `SCD_Assignment_02_FA23_BSE_111_FA23_BSE_114.docx` (and `SCD_Assignment_01,FA23-BSE-111,114.docx`, `SCD-Assignment-03.pdf`)  
**Prototype Asset Status:** `Bahmni_Attendance_Risk_Prototype.html` referenced in Assignment 2 Appendix A was not present on disk in this workspace; reconstructed and verified cleanly as `design/Bahmni_Attendance_Risk_Prototype.html` aligned with Assignment 2 Section 7 (Tables 7.1 & 7.2) and Assignment 3 test cases (`TC-01`–`TC-39`).

---

## 1. Consistency & Completeness Checklist

| Design Dimension | Assignment 2 Definition | Verification vs. Assignments 1 & 3 | Status |
|---|---|---|---|
| **Existing Entities (8)** | `Patient`, `Appointment`, `AppointmentService`, `AppointmentServiceType`, `AppointmentSpeciality`, `ServiceAvailability`, `Provider`, `Location` | Preserved unchanged in `src/bahmni_assistant/domain/entities.py` and SQLite schema (`storage/repository.py`). Booking commits independently (`TC-08`, `TC-19`). | **Sound (kept as-is)** |
| **Proposed AI Entities (7)** | `AIPrediction`, `ModelVersion`, `AIInferenceLog`, `ReviewDecision`, `OutreachAction`, `TrainingSample`, `PolicyVersion` | All 7 entities are complete. For Assignment 3 (`TC-09`, `TC-12`, `TC-13`, `TC-16`, `TC-17`, `TC-29`), `AIPrediction` stores numeric `confidence` (`0.0–1.0`) alongside `uncertainty_label`, and `AIInferenceLog` captures `request_id`, `output_summary`, `confidence`, `latency_ms`, and `model_version` without PII. | **Sound + A3 numeric confidence field aligned** |
| **Software Modules (5)** | `FeatureAdapter`, `PredictionService`, `SafetyPolicy`, `ReviewService`, `MonitoringService` | `PredictionService` sits behind an abstract adapter (`adapters/ai_provider.py`) supporting config-only swaps across `RulesOnlyBaseline`, `LogisticRegressionModel`, `GradientBoostedTreeModel`, and `ExternalHTTPProvider`. | **Sound (extended with `BookingService`, `AuditLogger`, `PrivacyEgressGateway`)** |
| **Safety Policy Rules** | Post-booking async scoring; no auto-cancel/overbook/booking mutation; abstention on missing/stale data; fail-closed on audit failure | Deterministic checks and output validation (`domain/validation.py`, `policy/safety_policy.py`) reject invalid probabilities/categories (`TC-07`, `TC-23`) and enforce `allow_auto_cancel=false`. | **Sound (kept as-is)** |
| **Human Review & Thresholds** | Mandatory human review (`ACCEPT`/`EDIT`/`REJECT`) before individualized high-risk outreach; `confidence` separated from `risk_probability` | Aligned cleanly with Assignment 3 `TC-12`/`TC-13`/`TC-29`: `confidence >= 0.75` and non-high risk auto-accepts; `confidence < 0.75` or `high` risk routes to `PENDING_REVIEW`. Rejected predictions are never applied (`TC-37`). | **Sound + A3 confidence gate aligned** |
| **Fallback Rules** | Timeout/outage/error falls back to `RulesOnlyBaseline` (`AI Unavailable`); insufficient/stale history abstains (`Insufficient Data`) | Verified by failure-injection tests (`TC-20`–`TC-25`) and live UI states. | **Sound (kept as-is)** |
| **UI Screens (14 variants)** | 5 existing + 8 proposed + `Risk Detail — Mobile` (430px) with purple AI (`#6A4FD6`) vs. teal rules (`#00796B`) attribution | Implemented in both the standalone clickable design prototype (`design/Bahmni_Attendance_Risk_Prototype.html`) and the live API-backed prototype (`src/bahmni_assistant/web/`). | **Complete** |
