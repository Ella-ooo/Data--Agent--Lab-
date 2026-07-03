"""Validation checks for lightweight ML baselines."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from data_agent_lab.validation.types import Severity, ValidationCheck


def validate_ml_baseline(
    metrics: dict[str, Any],
    rows: list[dict],
    *,
    output_csv: Path | None,
) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    n_used = int(metrics.get("n_used") or 0)
    feature_count = int(metrics.get("feature_count") or 0)
    submission_rows = int(metrics.get("submission_rows") or 0)
    problem_type = str(metrics.get("problem_type") or "unknown")

    checks.append(
        ValidationCheck(
            "ml_training_rows",
            Severity.ERROR if n_used == 0 else Severity.INFO,
            n_used > 0,
            f"ML baseline used {n_used} rows",
            {"n_used": n_used, "n_raw": metrics.get("n_raw"), "dropped_rows": metrics.get("dropped_rows")},
        )
    )
    checks.append(
        ValidationCheck(
            "ml_features_present",
            Severity.WARNING if feature_count == 0 else Severity.INFO,
            feature_count > 0,
            f"ML baseline used {feature_count} tabular features",
            {
                "features": metrics.get("features", []),
                "numeric_features": metrics.get("numeric_features", []),
                "categorical_features": metrics.get("categorical_features", []),
                "engine": metrics.get("engine"),
            },
        )
    )
    checks.append(
        ValidationCheck(
            "ml_submission_rows",
            Severity.ERROR if submission_rows == 0 else Severity.INFO,
            submission_rows > 0,
            f"Submission contains {submission_rows} rows",
            {"submission_rows": submission_rows},
        )
    )
    artifact_ok = output_csv is not None and output_csv.exists()
    checks.append(
        ValidationCheck(
            "ml_submission_artifact",
            Severity.ERROR if not artifact_ok else Severity.INFO,
            artifact_ok,
            f"Submission artifact exists: {output_csv}" if artifact_ok else "Submission artifact missing",
            {"output_csv": str(output_csv) if output_csv else None},
        )
    )
    validation_rows = int(metrics.get("validation_rows") or 0)
    metric_names = ("mae", "rmse", "accuracy", "roc_auc", "log_loss", "r2")
    metric_ok = any(metrics.get(name) is not None for name in metric_names) or metrics.get("validation_strategy", "").startswith("skipped")
    checks.append(
        ValidationCheck(
            "ml_validation_metric",
            Severity.WARNING if not metric_ok else Severity.INFO,
            metric_ok,
            f"Validation strategy={metrics.get('validation_strategy')}, rows={validation_rows}",
            {
                "validation_strategy": metrics.get("validation_strategy"),
                "validation_rows": validation_rows,
                "mae": metrics.get("mae"),
                "rmse": metrics.get("rmse"),
                "accuracy": metrics.get("accuracy"),
                "roc_auc": metrics.get("roc_auc"),
                "log_loss": metrics.get("log_loss"),
                "r2": metrics.get("r2"),
                "problem_type": problem_type,
            },
        )
    )
    pred_cols = [col for row in rows for col in row if str(col).startswith("predicted_")]
    bounded_required = bool(metrics.get("bounded_prediction")) or problem_type == "binary_classification" or any(
        term in str(metrics.get("target", "")).lower()
        for term in ("risk", "prob", "rate", "score")
    )
    range_ok = True
    for row in rows:
        for col, value in row.items():
            if not str(col).startswith("predicted_"):
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                range_ok = False
                continue
            if numeric < 0 or numeric > 1:
                range_ok = False
    passed = range_ok if bounded_required else bool(pred_cols)
    checks.append(
        ValidationCheck(
            "ml_prediction_range",
            Severity.WARNING if not passed else Severity.INFO,
            passed,
            "Predictions are bounded to [0, 1]"
            if bounded_required and range_ok
            else "Prediction columns are numeric"
            if passed
            else "Predictions outside expected range detected",
            {
                "prediction_columns": sorted(set(pred_cols)),
                "bounded_required": bounded_required,
                "prediction_min": metrics.get("prediction_min"),
                "prediction_max": metrics.get("prediction_max"),
            },
        )
    )
    return checks
