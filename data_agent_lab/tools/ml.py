"""Lightweight tabular ML baseline helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd


@dataclass
class MLBaselineResult:
    preview: list[dict]
    output_csv: Path | None
    metrics: dict[str, Any]
    error: str | None = None


def _json_float(value: object) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric != numeric or numeric in {float("inf"), float("-inf")}:
        return None
    return round(numeric, 6)


def _numeric_features(df: pd.DataFrame, target: str, id_col: str | None) -> list[str]:
    features: list[str] = []
    for col in df.columns:
        if col in {target, id_col}:
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            features.append(col)
    return features


def _feature_importance(df: pd.DataFrame, target: str, features: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not features:
        return rows
    y = df[target]
    for feature in features:
        corr = _json_float(df[feature].corr(y))
        rows.append(
            {
                "feature": feature,
                "score": abs(corr) if corr is not None else None,
                "direction": corr,
            }
        )
    rows.sort(key=lambda row: row["score"] if row["score"] is not None else -1, reverse=True)
    return rows


def _prediction_frame(
    df: pd.DataFrame,
    *,
    target: str,
    id_col: str | None,
) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    features = _numeric_features(df, target, id_col)
    if not features:
        baseline = float(df[target].mean())
        predictions = pd.Series([baseline] * len(df), index=df.index)
    else:
        weights = {}
        for feature in features:
            corr = _json_float(df[feature].corr(df[target]))
            weights[feature] = corr or 0.0
        total_weight = sum(abs(v) for v in weights.values())
        baseline = float(df[target].mean())
        if total_weight == 0:
            predictions = pd.Series([baseline] * len(df), index=df.index)
        else:
            centered = pd.DataFrame(index=df.index)
            for feature in features:
                std = df[feature].std()
                centered[feature] = 0.0 if not std else (df[feature] - df[feature].mean()) / std
            signal = sum(centered[feature] * weight for feature, weight in weights.items()) / total_weight
            predictions = (baseline + signal * float(df[target].std() or 0.0)).clip(0.0, 1.0)

    output = pd.DataFrame()
    if id_col:
        output[id_col] = df[id_col]
    else:
        output["row_id"] = range(1, len(df) + 1)
    output[f"predicted_{target}"] = predictions.round(6)
    importance = _feature_importance(df, target, features)
    diagnostics = {
        "target": target,
        "id_column": id_col,
        "features": features,
        "baseline": "correlation_weighted_numeric",
        "row_count": int(len(df)),
        "prediction_mean": _json_float(predictions.mean()),
        "target_mean": _json_float(df[target].mean()),
        "top_feature": importance[0] if importance else None,
    }
    return output, importance, diagnostics


def _fit_numeric_baseline(df: pd.DataFrame, *, target: str, id_col: str | None) -> dict[str, Any]:
    features = _numeric_features(df, target, id_col)
    weights = {}
    for feature in features:
        weights[feature] = _json_float(df[feature].corr(df[target])) or 0.0
    return {
        "features": features,
        "weights": weights,
        "target_mean": float(df[target].mean()),
        "target_std": float(df[target].std() or 0.0),
        "feature_means": {feature: float(df[feature].mean()) for feature in features},
        "feature_stds": {feature: float(df[feature].std() or 0.0) for feature in features},
    }


def _predict_numeric_baseline(df: pd.DataFrame, model: dict[str, Any]) -> pd.Series:
    features = model["features"]
    if not features:
        return pd.Series([model["target_mean"]] * len(df), index=df.index)
    total_weight = sum(abs(v) for v in model["weights"].values())
    if total_weight == 0:
        return pd.Series([model["target_mean"]] * len(df), index=df.index)
    signal = pd.Series([0.0] * len(df), index=df.index)
    for feature in features:
        std = model["feature_stds"][feature]
        centered = 0.0 if not std else (df[feature] - model["feature_means"][feature]) / std
        signal = signal + centered * model["weights"][feature]
    return (model["target_mean"] + (signal / total_weight) * model["target_std"]).clip(0.0, 1.0)


def _validation_metrics(df: pd.DataFrame, *, target: str, id_col: str | None) -> dict[str, Any]:
    if len(df) < 5:
        return {"validation_strategy": "skipped_small_sample"}
    holdout_size = max(1, int(round(len(df) * 0.3)))
    train_df = df.iloc[:-holdout_size].copy()
    valid_df = df.iloc[-holdout_size:].copy()
    if train_df.empty or valid_df.empty:
        return {"validation_strategy": "skipped_empty_split"}

    model = _fit_numeric_baseline(train_df, target=target, id_col=id_col)
    train_pred = _predict_numeric_baseline(train_df, model)
    y_pred = _predict_numeric_baseline(valid_df, model).reset_index(drop=True)
    y_true = valid_df[target].astype(float).reset_index(drop=True)
    errors = y_pred - y_true
    return {
        "validation_strategy": "last_30_percent_holdout",
        "train_rows": int(len(train_df)),
        "validation_rows": int(len(valid_df)),
        "mae": _json_float(errors.abs().mean()),
        "rmse": _json_float((errors.pow(2).mean()) ** 0.5),
        "train_prediction_mean": _json_float(train_pred.mean()),
        "validation_prediction_mean": _json_float(y_pred.mean()),
    }


def run_tabular_baseline(
    conn: duckdb.DuckDBPyConnection,
    *,
    table: str,
    target: str,
    id_col: str | None,
    output_csv: Path | None = None,
    metrics_json: Path | None = None,
    feature_importance_csv: Path | None = None,
) -> MLBaselineResult:
    if not target:
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error="ML target missing")
    df = conn.execute(f"SELECT * FROM {table}").fetchdf()
    if target not in df.columns:
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error=f"Target not found: {target}")
    if not pd.api.types.is_numeric_dtype(df[target]):
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error=f"Target must be numeric for baseline: {target}")
    if len(df) < 3:
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error="Not enough rows for ML baseline")

    clean_df = df.dropna(subset=[target]).copy()
    if clean_df.empty:
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error="No non-null target rows")
    for feature in _numeric_features(clean_df, target, id_col):
        clean_df[feature] = clean_df[feature].fillna(clean_df[feature].mean())

    predictions, importance, diagnostics = _prediction_frame(clean_df, target=target, id_col=id_col)
    validation = _validation_metrics(clean_df, target=target, id_col=id_col)
    metrics = {
        **diagnostics,
        **validation,
        "n_raw": int(len(df)),
        "n_used": int(len(clean_df)),
        "dropped_rows": int(len(df) - len(clean_df)),
        "feature_count": len(diagnostics["features"]),
        "submission_rows": int(len(predictions)),
    }

    if output_csv:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        predictions.to_csv(output_csv, index=False)
    if feature_importance_csv:
        feature_importance_csv.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(importance).to_csv(feature_importance_csv, index=False)
    if metrics_json:
        metrics_json.parent.mkdir(parents=True, exist_ok=True)
        metrics_json.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    preview = predictions.head(20).to_dict(orient="records")
    return MLBaselineResult(preview=preview, output_csv=output_csv, metrics=metrics)
