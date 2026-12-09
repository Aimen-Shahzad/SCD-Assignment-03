# Full-Scale Evaluation, Error Analysis & Adoption Decision (Q4)

**Script:** `eval/run_evaluation.py` (fixed `seed=42`, Python `3.9.6`, `scikit-learn==1.6.1`, `numpy==2.0.2`)  
**Raw Outputs:** `report_artifacts/reports/evaluation_results.json`, `report_artifacts/reports/evaluation_cases.csv`, `report_artifacts/logs/evaluation_run.log`

---

## Q4(a) Evaluation Setup

- **Dataset:** Chronological Bahmni-shaped synthetic generator (`data/synthetic_appointments.py`, `n=2400` total samples, seed `42`).
  - **Train:** `1440` (60%) | **Validation:** `480` (20%) | **Holdout Test:** `480` (20%: `413` common cases, `67` rare/edge cases).
  - **Label prevalence (Test):** `0.3688` overall (`0.3099` common, `0.7313` rare).
  - *Deviation from A1 pilot plan:* Because no local hospital Bahmni database was accessible in this academic environment, evaluation uses the seeded synthetic Bahmni-shaped dataset rather than live patient records.
- **Models Compared on Identical Test Set (`n=480`):**
  1. **Baseline:** `RulesOnlyBaseline` (`rules-baseline-v1.0.0`)
  2. **AI Model A:** `LogisticRegressionModel` (`logreg-v1.0.0`)
  3. **AI Model B:** `GradientBoostedTreeModel` (`gbt-v1.0.0`)
- **Metrics:** AUROC, AUPRC, Brier Score (calibration), Accuracy, Precision, Recall, F1, Confusion Matrix, p50/p95 Latency, Peak Traced Memory.

---

## Q4(b) Measured Results

### Overall Test Set (`n=480`)

| Model | AUROC | AUPRC | Brier | Accuracy | Precision | Recall | F1 | p95 Latency (ms) | Peak Mem (KB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `RulesOnlyBaseline` | 0.7238 | 0.5709 | 0.2285 | 0.6083 | 0.4814 | 0.8023 | 0.6017 | 0.0098 | 345.70 |
| `LogisticRegressionModel` | **0.7369** | **0.6441** | **0.1940** | 0.7125 | **0.7143** | 0.3672 | 0.4851 | 2.2905 | 606.67 |
| `GradientBoostedTreeModel` | 0.7350 | 0.6424 | 0.1948 | **0.7146** | 0.6923 | 0.4068 | 0.5125 | 2.7524 | 574.73 |

### Subgroup Breakdown: Common (`n=413`) vs. Rare (`n=67`)

| Model | Common AUROC | Common AUPRC | Common F1 | Rare AUROC | Rare AUPRC | Rare F1 |
|---|---:|---:|---:|---:|---:|---:|
| `RulesOnlyBaseline` | 0.6771 | 0.4472 | **0.5234** | **0.7285** | 0.8393 | **0.8624** |
| `LogisticRegressionModel` | 0.6802 | **0.4956** | 0.2375 | 0.6395 | 0.8367 | 0.8519 |
| `GradientBoostedTreeModel` | **0.6837** | 0.4896 | 0.3182 | 0.6406 | **0.8527** | 0.8381 |

### Assignment 1 Gate (`NFR-03`: ΔAUROC ≥ +0.03 over Rules Baseline) & Reliability

- `LogisticRegressionModel` ΔAUROC = `+0.0131` (**Does NOT meet** `>= 0.03` gate)
- `GradientBoostedTreeModel` ΔAUROC = `+0.0112` (**Does NOT meet** `>= 0.03` gate)
- **Reliability across 3 seeds (`42, 43, 44`) for GBT:** `[0.735, 0.7097, 0.6891]`, std = `0.0188` (`n=480` test set).

---

## Q4(c) Error Analysis (Top Failure Cases of `GradientBoostedTreeModel`)

From `error_analysis_top_cases` in `evaluation_results.json` (all are high-confidence false negatives `y_true=1, pred_label=0`):

1. **`SMP-01924` (Common, `y_true=1`, `prob=0.1028`, `conf=0.8278`, `abs_err=0.8972`)**: Orthopedics @ City Clinic, `lead_time=22d`, `prior_appts=2`, `prior_no_shows=0`, `sms_opt_in=True`. **Cause:** Zero prior no-shows suppressed GBT score despite 22-day lead time. **Fix:** Weight lead-time × low-visit-count interaction or adjust decision threshold below 0.50.
2. **`SMP-01926` (Common, `y_true=1`, `prob=0.1166`, `conf=0.9067`, `abs_err=0.8834`)**: Cardiology @ City Clinic, `lead_time=12d`, `prior_appts=13`, `prior_no_shows=0`, `sms_opt_in=False`. **Cause:** Strong clean prior history dominated SMS opt-out signal and stochastic life-event noise. **Fix:** Calibrated recall-oriented threshold (`0.35`) + SMS opt-out outreach rule.
3. **`SMP-02123` (Common, `y_true=1`, `prob=0.1235`, `conf=0.9012`, `abs_err=0.8765`)**: Dermatology @ City Clinic, `lead_time=14d`, `prior_appts=10`, `prior_no_shows=1`. **Cause:** Single prior miss out of 10 visits (`0.10` miss rate) fell in the flat low-risk region at cutoff `0.50`. **Fix:** Operating-point tuning for recall rather than default `0.50`.
4. **`SMP-02389` (Common, `y_true=1`, `prob=0.1243`, `conf=0.8706`, `abs_err=0.8757`)**: General Medicine @ City Clinic, `lead_time=21d`, `prior_appts=4`, `prior_no_shows=0`. **Cause:** Same pattern as `SMP-01924` — borderline 3-week lead time with zero prior no-shows. **Fix:** Deterministic rule trigger at `lead_time >= 21` (which `RulesOnlyBaseline` caught!).
5. **`SMP-02377` (Common, `y_true=1`, `prob=0.1268`, `conf=0.8986`, `abs_err=0.8732`)**: Pediatrics @ City Clinic, `lead_time=2d`, `prior_appts=6`, `prior_no_shows=1`. **Cause:** Short lead time + low prior miss rate; irreducible stochastic nonattendance not captured in booking metadata. **Fix:** Cannot be eliminated solely via model complexity; requires universal day-before SMS reminder baseline.
6. **Rare-case degradation (`n=67`, ML AUROC `0.640` vs Rules `0.7285`):** Sparse training count (~12% rare samples) caused GBT and LR to rank rare extremes worse than simple deterministic rules. **Fix:** Route rare/extreme lead-time cases (`>60d`) through human review / rules fallback (`SafetyPolicy`).

---

## Q4(d) Decision & Justification

**Decision: Keep `RulesOnlyBaseline` as the default operational baseline and adopt the AI component ONLY as an optional, shadow/advisory Hybrid (`Hybrid with Mandatory Human Review`) pending real-data validation — DO NOT deploy autonomous AI replacement yet.**

**Justification:**
1. **Negative `NFR-03` gate result:** Neither `LogisticRegressionModel` (`+0.0131`) nor `GradientBoostedTreeModel` (`+0.0112`) met the predeclared Assignment 1 target of `+0.03` AUROC over `RulesOnlyBaseline`.
2. **Subgroup risk on rare cases:** Both ML models scored lower AUROC on rare cases (`0.6395` / `0.6406`) than deterministic rules (`0.7285`), and had much lower overall recall at `0.50` cutoff (`0.3672` / `0.4068` vs `0.8023`).
3. **Where AI still adds value:** ML significantly improved probability calibration (Brier `0.1940` vs `0.2285`), AUPRC (`0.6441` vs `0.5709`), and false-positive reduction (`FP=26` vs `153`) within `~2.3–2.8 ms` p95 latency (well below `500 ms`).
4. **Required human verification & pre-deployment checks:** Any high-risk or low-confidence (`<0.75`) advisory output requires staff approval (`ReviewService`); before any clinical pilot, the model must be retrained and re-evaluated on approved, de-identified local Bahmni historical data with subgroup fairness audits and threshold tuning.
