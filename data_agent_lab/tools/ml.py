"""Tabular ML baseline helpers for competition-style tasks."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import duckdb
import pandas as pd


ProblemType = Literal["binary_classification", "regression"]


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


def _detect_problem_type(y: pd.Series) -> ProblemType:
    non_null = y.dropna()
    if non_null.empty:
        return "regression"
    values = set(non_null.unique().tolist())
    if values and values.issubset({0, 1, 0.0, 1.0, False, True}) and len(values) <= 2:
        return "binary_classification"
    return "regression"


def _bounded_probability_target(target: str, y: pd.Series) -> bool:
    name = target.lower()
    name_hint = any(term in name for term in ("risk", "prob", "probability", "rate", "score"))
    numeric = pd.to_numeric(y, errors="coerce").dropna()
    if numeric.empty:
        return False
    return name_hint and float(numeric.min()) >= 0.0 and float(numeric.max()) <= 1.0


def _feature_columns(df: pd.DataFrame, target: str, id_col: str | None) -> list[str]:
    excluded = {target}
    if id_col:
        excluded.add(id_col)
    features: list[str] = []
    for col in df.columns:
        if col in excluded:
            continue
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            features.append(col)
            continue
        is_categorical = isinstance(series.dtype, pd.CategoricalDtype)
        if pd.api.types.is_string_dtype(series) or is_categorical:
            # Avoid treating free-text or unique row identifiers as model features.
            unique_ratio = series.nunique(dropna=True) / max(len(series), 1)
            if unique_ratio <= 0.8:
                features.append(col)
    return features


def _numeric_features(df: pd.DataFrame, target: str, id_col: str | None) -> list[str]:
    features: list[str] = []
    for col in df.columns:
        if col in {target, id_col}:
            continue
        if pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
            features.append(col)
    return features


def _split_frame(df: pd.DataFrame, *, target: str, problem_type: ProblemType) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    if len(df) < 5:
        return df.copy(), df.iloc[0:0].copy(), "skipped_small_sample"

    test_size = max(1, int(round(len(df) * 0.3)))
    test_fraction = min(0.5, test_size / len(df))
    stratify = None
    if problem_type == "binary_classification":
        counts = df[target].value_counts(dropna=False)
        if len(counts) == 2 and int(counts.min()) >= 2 and test_size >= 2:
            stratify = df[target]

    try:
        from sklearn.model_selection import train_test_split

        train_df, valid_df = train_test_split(
            df,
            test_size=test_fraction,
            random_state=42,
            shuffle=True,
            stratify=stratify,
        )
        return train_df.copy(), valid_df.copy(), "holdout_30_percent_random"
    except Exception:
        train_df = df.iloc[:-test_size].copy()
        valid_df = df.iloc[-test_size:].copy()
        return train_df, valid_df, "last_30_percent_holdout"


def _prediction_output(df: pd.DataFrame, *, id_col: str | None, target: str, predictions: pd.Series) -> pd.DataFrame:
    output = pd.DataFrame()
    if id_col:
        output[id_col] = df[id_col].values
    else:
        output["row_id"] = range(1, len(df) + 1)
    output[f"predicted_{target}"] = predictions.reset_index(drop=True).round(6)
    return output


def _numeric_feature_importance(df: pd.DataFrame, target: str, features: list[str]) -> list[dict[str, Any]]:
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
                "source": "correlation",
            }
        )
    rows.sort(key=lambda row: row["score"] if row["score"] is not None else -1, reverse=True)
    return rows


def _classification_metrics(y_true: pd.Series, y_pred: pd.Series) -> dict[str, Any]:
    pred_label = (y_pred >= 0.5).astype(int)
    metrics: dict[str, Any] = {
        "accuracy": _json_float((pred_label.reset_index(drop=True) == y_true.astype(int).reset_index(drop=True)).mean()),
        "positive_rate": _json_float(y_pred.mean()),
    }
    try:
        from sklearn.metrics import log_loss, roc_auc_score

        if y_true.nunique(dropna=True) == 2:
            metrics["roc_auc"] = _json_float(roc_auc_score(y_true, y_pred))
            metrics["log_loss"] = _json_float(log_loss(y_true, y_pred.clip(1e-6, 1 - 1e-6)))
    except Exception:
        pass
    return metrics


def _regression_metrics(y_true: pd.Series, y_pred: pd.Series) -> dict[str, Any]:
    errors = y_pred.reset_index(drop=True) - y_true.astype(float).reset_index(drop=True)
    metrics = {
        "mae": _json_float(errors.abs().mean()),
        "rmse": _json_float((errors.pow(2).mean()) ** 0.5),
    }
    try:
        from sklearn.metrics import r2_score

        metrics["r2"] = _json_float(r2_score(y_true, y_pred))
    except Exception:
        pass
    return metrics


def _score_predictions(y_true: pd.Series, y_pred: pd.Series, *, problem_type: ProblemType) -> dict[str, Any]:
    if y_true.empty or y_pred.empty:
        return {}
    if problem_type == "binary_classification":
        return _classification_metrics(y_true, y_pred)
    return _regression_metrics(y_true, y_pred)


def _fit_numeric_baseline(
    df: pd.DataFrame,
    *,
    target: str,
    id_col: str | None,
    problem_type: ProblemType,
) -> dict[str, Any]:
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
        "problem_type": problem_type,
    }


def _predict_numeric_baseline(df: pd.DataFrame, model: dict[str, Any]) -> pd.Series:
    features = model["features"]
    if not features:
        predictions = pd.Series([model["target_mean"]] * len(df), index=df.index)
    else:
        total_weight = sum(abs(v) for v in model["weights"].values())
        if total_weight == 0:
            predictions = pd.Series([model["target_mean"]] * len(df), index=df.index)
        else:
            signal = pd.Series([0.0] * len(df), index=df.index)
            for feature in features:
                std = model["feature_stds"][feature]
                centered = 0.0 if not std else (df[feature] - model["feature_means"][feature]) / std
                signal = signal + centered * model["weights"][feature]
            predictions = model["target_mean"] + (signal / total_weight) * model["target_std"]

    if model.get("problem_type") == "binary_classification":
        return predictions.clip(0.0, 1.0)
    return predictions


def _run_fallback_baseline(
    df: pd.DataFrame,
    *,
    target: str,
    id_col: str | None,
    problem_type: ProblemType,
) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    features = _numeric_features(df, target, id_col)
    for feature in features:
        df[feature] = df[feature].fillna(df[feature].mean())

    train_df, valid_df, validation_strategy = _split_frame(df, target=target, problem_type=problem_type)
    model = _fit_numeric_baseline(train_df, target=target, id_col=id_col, problem_type=problem_type)
    validation: dict[str, Any] = {"validation_strategy": validation_strategy}
    if not valid_df.empty:
        y_pred = _predict_numeric_baseline(valid_df, model)
        if _bounded_probability_target(target, df[target]):
            y_pred = y_pred.clip(0.0, 1.0)
        validation.update(
            {
                "train_rows": int(len(train_df)),
                "validation_rows": int(len(valid_df)),
                **_score_predictions(valid_df[target], y_pred, problem_type=problem_type),
                "validation_prediction_mean": _json_float(y_pred.mean()),
            }
        )

    final_model = _fit_numeric_baseline(df, target=target, id_col=id_col, problem_type=problem_type)
    full_pred = _predict_numeric_baseline(df, final_model)
    bounded_target = _bounded_probability_target(target, df[target])
    if bounded_target:
        full_pred = full_pred.clip(0.0, 1.0)
    output = _prediction_output(df, id_col=id_col, target=target, predictions=full_pred)
    importance = _numeric_feature_importance(df, target, features)
    diagnostics = {
        "target": target,
        "id_column": id_col,
        "features": features,
        "numeric_features": features,
        "categorical_features": [],
        "engine": "correlation_weighted_numeric",
        "problem_type": problem_type,
        "row_count": int(len(df)),
        "prediction_mean": _json_float(full_pred.mean()),
        "prediction_min": _json_float(full_pred.min()),
        "prediction_max": _json_float(full_pred.max()),
        "bounded_prediction": bounded_target,
        "target_mean": _json_float(df[target].mean()),
        "top_feature": importance[0] if importance else None,
        **validation,
    }
    return output, importance, diagnostics


def _one_hot_encoder() -> Any:
    from sklearn.preprocessing import OneHotEncoder

    try:
        return OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        return OneHotEncoder(handle_unknown="ignore", sparse=False)


def _build_sklearn_pipeline(
    *,
    problem_type: ProblemType,
    numeric_features: list[str],
    categorical_features: list[str],
    model_name: str | None = None,
) -> Any:
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", _one_hot_encoder()),
        ]
    )
    transformer_steps: list[tuple[str, Any, list[str]]] = []
    if numeric_features:
        transformer_steps.append(("num", numeric_pipeline, numeric_features))
    if categorical_features:
        transformer_steps.append(("cat", categorical_pipeline, categorical_features))

    preprocessor = ColumnTransformer(transformer_steps)
    model: Any
    if problem_type == "binary_classification" and model_name == "RandomForestClassifier":
        model = RandomForestClassifier(n_estimators=50, min_samples_leaf=1, random_state=42, class_weight="balanced")
    elif problem_type == "regression" and model_name == "RandomForestRegressor":
        model = RandomForestRegressor(n_estimators=50, min_samples_leaf=1, random_state=42)
    elif problem_type == "binary_classification":
        model = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)
    else:
        model = Ridge(alpha=1.0, random_state=42)
    return Pipeline(steps=[("preprocessor", preprocessor), ("model", model)])


def _candidate_model_names(problem_type: ProblemType) -> list[str]:
    if problem_type == "binary_classification":
        return ["LogisticRegression", "RandomForestClassifier"]
    return ["Ridge", "RandomForestRegressor"]


def _selection_metric(metrics: dict[str, Any], *, problem_type: ProblemType) -> tuple[float, str]:
    if problem_type == "binary_classification":
        if metrics.get("roc_auc") is not None:
            return float(metrics["roc_auc"]), "roc_auc"
        if metrics.get("accuracy") is not None:
            return float(metrics["accuracy"]), "accuracy"
        return float("-inf"), "missing_classification_metric"
    if metrics.get("rmse") is not None:
        return -float(metrics["rmse"]), "rmse"
    if metrics.get("mae") is not None:
        return -float(metrics["mae"]), "mae"
    return float("-inf"), "missing_regression_metric"


def _sklearn_feature_importance(pipeline: Any) -> list[dict[str, Any]]:
    try:
        names = pipeline.named_steps["preprocessor"].get_feature_names_out()
        model = pipeline.named_steps["model"]
        coefs = getattr(model, "coef_", None)
        importances = getattr(model, "feature_importances_", None)
        if coefs is None and importances is None:
            return []
        values = importances if importances is not None else coefs[0] if getattr(coefs, "ndim", 1) > 1 else coefs
        rows = []
        for raw_name, value in zip(names, values, strict=False):
            name = str(raw_name).replace("num__", "").replace("cat__", "")
            score = _json_float(abs(value))
            direction = _json_float(value)
            rows.append({"feature": name, "score": score, "direction": direction, "source": "model_importance" if importances is not None else "model_coef"})
        rows.sort(key=lambda row: row["score"] if row["score"] is not None else -1, reverse=True)
        return rows
    except Exception:
        return []


def _predict_sklearn(pipeline: Any, x: pd.DataFrame, *, problem_type: ProblemType) -> pd.Series:
    if problem_type == "binary_classification" and hasattr(pipeline.named_steps["model"], "predict_proba"):
        pred = pipeline.predict_proba(x)[:, 1]
    else:
        pred = pipeline.predict(x)
    series = pd.Series(pred, index=x.index)
    if problem_type == "binary_classification":
        return series.clip(0.0, 1.0)
    return series


def _run_sklearn_baseline(
    df: pd.DataFrame,
    *,
    target: str,
    id_col: str | None,
    problem_type: ProblemType,
) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    features = _feature_columns(df, target, id_col)
    numeric_features = [
        col
        for col in features
        if pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col])
    ]
    categorical_features = [col for col in features if col not in numeric_features]
    if not features:
        raise ValueError("No usable tabular features for sklearn baseline")
    if problem_type == "binary_classification" and df[target].nunique(dropna=True) < 2:
        raise ValueError("Binary classification baseline requires both classes")

    train_df, valid_df, validation_strategy = _split_frame(df, target=target, problem_type=problem_type)
    candidates: list[dict[str, Any]] = []
    best_name = _candidate_model_names(problem_type)[0]
    best_score = float("-inf")
    metric_name = "missing_metric"
    for candidate_name in _candidate_model_names(problem_type):
        pipeline = _build_sklearn_pipeline(
            problem_type=problem_type,
            numeric_features=numeric_features,
            categorical_features=categorical_features,
            model_name=candidate_name,
        )
        pipeline.fit(train_df[features], train_df[target])
        candidate_metrics: dict[str, Any] = {"model": candidate_name}
        if not valid_df.empty:
            y_pred = _predict_sklearn(pipeline, valid_df[features], problem_type=problem_type)
            if _bounded_probability_target(target, df[target]):
                y_pred = y_pred.clip(0.0, 1.0)
            candidate_metrics.update(_score_predictions(valid_df[target], y_pred, problem_type=problem_type))
            candidate_metrics["validation_prediction_mean"] = _json_float(y_pred.mean())
        score, metric_name = _selection_metric(candidate_metrics, problem_type=problem_type)
        candidate_metrics["selection_score"] = _json_float(score)
        candidate_metrics["selection_metric"] = metric_name
        candidates.append(candidate_metrics)
        if score > best_score:
            best_score = score
            best_name = candidate_name

    selected = next((item for item in candidates if item["model"] == best_name), candidates[0])
    validation: dict[str, Any] = {
        "validation_strategy": validation_strategy,
        "train_rows": int(len(train_df)) if not valid_df.empty else None,
        "validation_rows": int(len(valid_df)),
        **{key: value for key, value in selected.items() if key not in {"model", "selection_score", "selection_metric"}},
    }

    final_pipeline = _build_sklearn_pipeline(
        problem_type=problem_type,
        numeric_features=numeric_features,
        categorical_features=categorical_features,
        model_name=best_name,
    )
    final_pipeline.fit(df[features], df[target])
    full_pred = _predict_sklearn(final_pipeline, df[features], problem_type=problem_type)
    bounded_target = _bounded_probability_target(target, df[target])
    if bounded_target:
        full_pred = full_pred.clip(0.0, 1.0)
    output = _prediction_output(df, id_col=id_col, target=target, predictions=full_pred)
    importance = _sklearn_feature_importance(final_pipeline)
    diagnostics = {
        "target": target,
        "id_column": id_col,
        "features": features,
        "numeric_features": numeric_features,
        "categorical_features": categorical_features,
        "engine": "sklearn_pipeline",
        "model": best_name,
        "selected_model": best_name,
        "candidate_models": candidates,
        "selection_metric": selected.get("selection_metric"),
        "problem_type": problem_type,
        "row_count": int(len(df)),
        "prediction_mean": _json_float(full_pred.mean()),
        "prediction_min": _json_float(full_pred.min()),
        "prediction_max": _json_float(full_pred.max()),
        "bounded_prediction": bounded_target,
        "target_mean": _json_float(df[target].mean()),
        "top_feature": importance[0] if importance else None,
        **validation,
    }
    return output, importance, diagnostics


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
    if not pd.api.types.is_numeric_dtype(df[target]) and not pd.api.types.is_bool_dtype(df[target]):
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error=f"Target must be numeric for baseline: {target}")
    if len(df) < 3:
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error="Not enough rows for ML baseline")

    clean_df = df.dropna(subset=[target]).copy()
    if clean_df.empty:
        return MLBaselineResult(preview=[], output_csv=None, metrics={}, error="No non-null target rows")

    problem_type = _detect_problem_type(clean_df[target])
    try:
        predictions, importance, diagnostics = _run_sklearn_baseline(
            clean_df,
            target=target,
            id_col=id_col,
            problem_type=problem_type,
        )
    except Exception as exc:
        predictions, importance, diagnostics = _run_fallback_baseline(
            clean_df,
            target=target,
            id_col=id_col,
            problem_type=problem_type,
        )
        diagnostics["engine_fallback_reason"] = str(exc)

    metrics = {
        **diagnostics,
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
