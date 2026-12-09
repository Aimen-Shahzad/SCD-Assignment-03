"""Local supervised ML models (LogisticRegressionModel & GradientBoostedTreeModel)."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from bahmni_assistant.adapters.ai_provider import PredictionService
from bahmni_assistant.config import PROJECT_ROOT
from bahmni_assistant.domain.entities import StandardPredictionResult, ValidatedFeatures

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.synthetic_appointments import generate_synthetic_dataset  # noqa: E402

NUMERIC_COLS = [
    "lead_time_days",
    "prior_appointments",
    "prior_no_shows",
    "prior_miss_rate",
    "age_years",
    "day_of_week",
    "appointment_hour",
    "sms_opt_in",
]
CATEGORICAL_COLS = ["service_name", "service_type", "speciality", "location_name"]


def _row_to_feature_dict(row: dict[str, Any]) -> dict[str, Any]:
    prior_appts = max(1, int(row["prior_appointments"]))
    prior_no_shows = int(row["prior_no_shows"])
    return {
        "lead_time_days": int(row["lead_time_days"]),
        "prior_appointments": prior_appts,
        "prior_no_shows": prior_no_shows,
        "prior_miss_rate": prior_no_shows / prior_appts,
        "age_years": int(row["age_years"]),
        "day_of_week": int(row["day_of_week"]),
        "appointment_hour": int(row["appointment_hour"]),
        "sms_opt_in": 1 if bool(row["sms_opt_in"]) else 0,
        "service_name": str(row["service_name"]),
        "service_type": str(row["service_type"]),
        "speciality": str(row["speciality"]),
        "location_name": str(row["location_name"]),
    }


def _rows_to_matrix(rows: list[dict[str, Any]]) -> list[list[Any]]:
    feats = [_row_to_feature_dict(r) for r in rows]
    return [[f[c] for c in NUMERIC_COLS + CATEGORICAL_COLS] for f in feats]


class _DictArrayWrapper:
    """Minimal tabular wrapper so scikit-learn ColumnTransformer works without pandas."""

    @staticmethod
    def transform_rows(rows: list[dict[str, Any]]) -> np.ndarray:
        return np.array(_rows_to_matrix(rows), dtype=object)


def _build_preprocessor() -> ColumnTransformer:
    num_idx = list(range(len(NUMERIC_COLS)))
    cat_idx = list(range(len(NUMERIC_COLS), len(NUMERIC_COLS) + len(CATEGORICAL_COLS)))
    return ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), num_idx),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_idx),
        ]
    )


class SklearnAttendanceModel(PredictionService):
    """Base adapter wrapping a fitted scikit-learn pipeline behind PredictionService."""

    def __init__(
        self,
        provider_name: str,
        model_version: str,
        estimator: Any,
        seed: int = 42,
        train_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_version = model_version
        self.seed = seed
        self._pipeline = Pipeline(
            steps=[("prep", _build_preprocessor()), ("clf", estimator)]
        )
        rows = train_rows if train_rows is not None else generate_synthetic_dataset(seed=seed).train
        x_train = _DictArrayWrapper.transform_rows(rows)
        y_train = np.array([int(r["label"]) for r in rows], dtype=int)
        self._pipeline.fit(x_train, y_train)
        digest_src = json.dumps(
            {"provider": provider_name, "version": model_version, "n": len(rows), "seed": seed},
            sort_keys=True,
        ).encode("utf-8")
        self.artifact_hash = hashlib.sha256(digest_src).hexdigest()[:16]

    def _explain(self, features: ValidatedFeatures, prob: float) -> list[str]:
        reasons: list[str] = []
        miss_rate = features.prior_no_shows / max(1, features.prior_appointments)
        if miss_rate >= 0.3:
            reasons.append(
                f"High prior miss rate ({features.prior_no_shows}/{features.prior_appointments})"
            )
        if features.lead_time_days >= 14:
            reasons.append(f"Extended booking lead time ({features.lead_time_days} days)")
        if not features.sms_opt_in:
            reasons.append("Patient not opted into SMS reminders")
        if features.location_name in {"Rural Outreach", "Diagnostic Wing"}:
            reasons.append(f"Clinic access context ({features.location_name})")
        if not reasons:
            reasons.append(
                f"Predicted attendance pattern for {features.service_name} (p={prob:.2f})"
            )
        return reasons[:3]

    def predict_risk(self, features: ValidatedFeatures) -> StandardPredictionResult:
        """Predict bounded no-show probability and separate statistical confidence."""
        t0 = time.perf_counter()
        row = {
            "lead_time_days": features.lead_time_days,
            "prior_appointments": features.prior_appointments,
            "prior_no_shows": features.prior_no_shows,
            "age_years": features.age_years,
            "day_of_week": features.day_of_week,
            "appointment_hour": features.appointment_hour,
            "sms_opt_in": features.sms_opt_in,
            "service_name": features.service_name,
            "service_type": features.service_type,
            "speciality": features.speciality,
            "location_name": features.location_name,
        }
        x = _DictArrayWrapper.transform_rows([row])
        prob = float(self._pipeline.predict_proba(x)[0, 1])
        prob = round(min(1.0, max(0.0, prob)), 4)

        # Confidence reflects prediction margin & sample history stability (separate from risk!)
        history_factor = min(1.0, features.prior_appointments / 5.0)
        margin = abs(prob - 0.5) * 2.0
        rare_penalty = 0.12 if features.lead_time_days > 60 else 0.0
        confidence = round(
            min(0.99, max(0.10, 0.45 + 0.40 * margin + 0.15 * history_factor - rare_penalty)),
            4,
        )

        risk_tier = "high" if prob >= 0.65 else ("medium" if prob >= 0.35 else "low")
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        return StandardPredictionResult(
            risk_probability=prob,
            confidence=confidence,
            predicted_label=1 if prob >= 0.5 else 0,
            risk_tier=risk_tier,
            model_version=self.model_version,
            latency_ms=latency_ms,
            quality_status="OK",
            provider_name=self.provider_name,
            explanation=self._explain(features, prob),
            used_fallback=False,
        )


class LogisticRegressionModel(SklearnAttendanceModel):
    """LogisticRegressionModel (A2 Table 1.1)."""

    def __init__(
        self, seed: int = 42, train_rows: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(
            provider_name="logistic_regression",
            model_version="logreg-v1.0.0",
            estimator=LogisticRegression(max_iter=1000, random_state=seed, C=1.0),
            seed=seed,
            train_rows=train_rows,
        )


class GradientBoostedTreeModel(SklearnAttendanceModel):
    """GradientBoostedTreeModel (A2 Table 1.1)."""

    def __init__(
        self, seed: int = 42, train_rows: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(
            provider_name="gradient_boosted_tree",
            model_version="gbt-v1.0.0",
            estimator=GradientBoostingClassifier(
                n_estimators=120, learning_rate=0.06, max_depth=3, random_state=seed
            ),
            seed=seed,
            train_rows=train_rows,
        )


def save_model_metadata(model: SklearnAttendanceModel, out_dir: Path) -> Path:
    """Persist non-sensitive ModelVersion provenance metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / f"{model.provider_name}_metadata.json"
    meta_path.write_text(
        json.dumps(
            {
                "model_version_id": model.model_version,
                "provider_name": model.provider_name,
                "artifact_hash": model.artifact_hash,
                "seed": model.seed,
                "status": "active",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return meta_path
