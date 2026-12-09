"""Reproducible fixed-seed evaluation: RulesOnlyBaseline vs LogisticRegression vs GBT."""

from __future__ import annotations

import csv
import json
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bahmni_assistant.adapters.ai_provider import PredictionService  # noqa: E402
from bahmni_assistant.adapters.ml_models import (  # noqa: E402
    GradientBoostedTreeModel,
    LogisticRegressionModel,
)
from bahmni_assistant.adapters.rules_baseline import RulesOnlyBaseline  # noqa: E402
from bahmni_assistant.domain.entities import ValidatedFeatures  # noqa: E402
from data.synthetic_appointments import generate_synthetic_dataset  # noqa: E402


def _row_to_validated_features(row: dict[str, Any]) -> ValidatedFeatures:
    return ValidatedFeatures(
        appointment_id=str(row["appointment_id"]),
        pseudonymous_ref=str(row["pseudonymous_ref"]),
        lead_time_days=int(row["lead_time_days"]),
        prior_appointments=int(row["prior_appointments"]),
        prior_no_shows=int(row["prior_no_shows"]),
        age_years=int(row["age_years"]),
        service_name=str(row["service_name"]),
        service_type=str(row["service_type"]),
        speciality=str(row["speciality"]),
        location_name=str(row["location_name"]),
        day_of_week=int(row["day_of_week"]),
        appointment_hour=int(row["appointment_hour"]),
        sms_opt_in=bool(row["sms_opt_in"]),
        feature_age_hours=float(row.get("feature_age_hours", 0.5)),
    )


def _compute_metrics(y_true: list[int], probs: list[float]) -> dict[str, Any]:
    y_arr = np.array(y_true, dtype=int)
    p_arr = np.array(probs, dtype=float)
    preds = (p_arr >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_arr, preds, labels=[0, 1]).ravel()
    return {
        "n": int(len(y_arr)),
        "prevalence": round(float(y_arr.mean()), 4),
        "auroc": round(float(roc_auc_score(y_arr, p_arr)), 4),
        "auprc": round(float(average_precision_score(y_arr, p_arr)), 4),
        "brier_score": round(float(brier_score_loss(y_arr, p_arr)), 4),
        "accuracy": round(float(accuracy_score(y_arr, preds)), 4),
        "precision": round(float(precision_score(y_arr, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_arr, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_arr, preds, zero_division=0)), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def _evaluate_model(
    model: PredictionService,
    test_rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    y_all: list[int] = []
    p_all: list[float] = []
    latencies: list[float] = []
    per_case: list[dict[str, Any]] = []

    tracemalloc.start()
    for row in test_rows:
        vf = _row_to_validated_features(row)
        t0 = time.perf_counter()
        res = model.predict_risk(vf)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(dt_ms)
        y_all.append(int(row["label"]))
        p_all.append(float(res.risk_probability))
        per_case.append(
            {
                "sample_id": row["sample_id"],
                "case_group": row["case_group"],
                "y_true": int(row["label"]),
                "prob": float(res.risk_probability),
                "confidence": float(res.confidence),
                "pred_label": int(res.risk_probability >= 0.5),
                "lead_time_days": row["lead_time_days"],
                "prior_appointments": row["prior_appointments"],
                "prior_no_shows": row["prior_no_shows"],
                "service_name": row["service_name"],
                "location_name": row["location_name"],
                "sms_opt_in": row["sms_opt_in"],
            }
        )
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    common_idx = [i for i, r in enumerate(test_rows) if r["case_group"] == "common"]
    rare_idx = [i for i, r in enumerate(test_rows) if r["case_group"] == "rare"]
    lat_sorted = sorted(latencies)
    p50 = lat_sorted[len(lat_sorted) // 2]
    p95 = lat_sorted[min(len(lat_sorted) - 1, int(0.95 * (len(lat_sorted) - 1)))]

    summary = {
        "model_version": model.model_version,
        "provider_name": model.provider_name,
        "overall": _compute_metrics(y_all, p_all),
        "common_cases": _compute_metrics(
            [y_all[i] for i in common_idx], [p_all[i] for i in common_idx]
        ),
        "rare_cases": _compute_metrics(
            [y_all[i] for i in rare_idx], [p_all[i] for i in rare_idx]
        ),
        "latency_ms": {
            "mean": round(float(np.mean(latencies)), 4),
            "p50": round(float(p50), 4),
            "p95": round(float(p95), 4),
        },
        "peak_memory_kb": round(peak_bytes / 1024.0, 2),
    }
    return summary, per_case


def run_evaluation(
    seed: int = 42,
    n_samples: int = 2400,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Run reproducible baseline vs AI evaluation and export JSON + CSV artifacts."""
    bundle = generate_synthetic_dataset(n_samples=n_samples, seed=seed)
    models: dict[str, PredictionService] = {
        "rules_only": RulesOnlyBaseline(),
        "logistic_regression": LogisticRegressionModel(seed=seed, train_rows=bundle.train),
        "gradient_boosted_tree": GradientBoostedTreeModel(seed=seed, train_rows=bundle.train),
    }

    results: dict[str, Any] = {}
    cases_by_model: dict[str, list[dict[str, Any]]] = {}
    for name, model in models.items():
        summary, cases = _evaluate_model(model, bundle.test)
        results[name] = summary
        cases_by_model[name] = cases

    # Multi-seed reliability note for GBT vs Rules
    seed_aurocs: list[float] = []
    for s in (42, 43, 44):
        b = generate_synthetic_dataset(n_samples=n_samples, seed=s)
        gbt = GradientBoostedTreeModel(seed=s, train_rows=b.train)
        s_sum, _ = _evaluate_model(gbt, b.test)
        seed_aurocs.append(s_sum["overall"]["auroc"])

    # Collect top 8 misclassified AI (GBT) error cases for Q4(c) error analysis
    gbt_errors = [
        {**c, "abs_err": round(abs(c["y_true"] - c["prob"]), 4)}
        for c in cases_by_model["gradient_boosted_tree"]
        if c["pred_label"] != c["y_true"]
    ]
    gbt_errors.sort(key=lambda x: x["abs_err"], reverse=True)

    rules_auroc = results["rules_only"]["overall"]["auroc"]
    lr_auroc = results["logistic_regression"]["overall"]["auroc"]
    gbt_auroc = results["gradient_boosted_tree"]["overall"]["auroc"]

    report = {
        "seed": seed,
        "dataset": {
            "source": "data/synthetic_appointments.py (Bahmni-shaped synthetic generator)",
            "total_samples": n_samples,
            "train_size": len(bundle.train),
            "val_size": len(bundle.val),
            "test_size": len(bundle.test),
            "common_test_size": sum(1 for r in bundle.test if r["case_group"] == "common"),
            "rare_test_size": sum(1 for r in bundle.test if r["case_group"] == "rare"),
        },
        "models": results,
        "nfr03_gate_check": {
            "target_delta_auroc": 0.03,
            "lr_vs_rules_delta": round(lr_auroc - rules_auroc, 4),
            "gbt_vs_rules_delta": round(gbt_auroc - rules_auroc, 4),
            "lr_meets_gate": (lr_auroc - rules_auroc) >= 0.03,
            "gbt_meets_gate": (gbt_auroc - rules_auroc) >= 0.03,
        },
        "reliability": {
            "gbt_aurocs_across_seeds_42_43_44": seed_aurocs,
            "gbt_auroc_std": round(float(np.std(seed_aurocs)), 4),
        },
        "error_analysis_top_cases": gbt_errors[:8],
    }

    target_dir = out_dir or (PROJECT_ROOT / "report_artifacts" / "reports")
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "evaluation_results.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    csv_path = target_dir / "evaluation_cases.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "sample_id",
                "case_group",
                "y_true",
                "rules_prob",
                "logreg_prob",
                "gbt_prob",
                "lead_time_days",
                "prior_appointments",
                "prior_no_shows",
                "service_name",
                "location_name",
            ]
        )
        for i in range(len(bundle.test)):
            rc = cases_by_model["rules_only"][i]
            lc = cases_by_model["logistic_regression"][i]
            gc = cases_by_model["gradient_boosted_tree"][i]
            writer.writerow(
                [
                    rc["sample_id"],
                    rc["case_group"],
                    rc["y_true"],
                    rc["prob"],
                    lc["prob"],
                    gc["prob"],
                    rc["lead_time_days"],
                    rc["prior_appointments"],
                    rc["prior_no_shows"],
                    rc["service_name"],
                    rc["location_name"],
                ]
            )
    return report


if __name__ == "__main__":
    out = run_evaluation()
    print(json.dumps(out["models"], indent=2))
    print("NFR-03 Gate:", json.dumps(out["nfr03_gate_check"], indent=2))
