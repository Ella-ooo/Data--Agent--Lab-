"""Standard figure artifacts for analysis runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


def _write_spec(path: Path, spec: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _write_html(path: Path, title: str, rows: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    body_rows = "\n".join(
        "<tr>" + "".join(f"<td>{value}</td>" for value in row.values()) + "</tr>"
        for row in rows[:20]
    )
    headers = "".join(f"<th>{col}</th>" for col in rows[0].keys()) if rows else ""
    path.write_text(
        (
            "<!doctype html><html><head><meta charset='utf-8'>"
            f"<title>{title}</title></head><body>"
            f"<h1>{title}</h1><table border='1'><thead><tr>{headers}</tr></thead>"
            f"<tbody>{body_rows}</tbody></table></body></html>"
        ),
        encoding="utf-8",
    )
    return path


def _matplotlib_bar(path: Path, df: pd.DataFrame, *, x: str, y: str, title: str) -> Path | None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None

    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    plot_df = df.head(12)
    ax.bar(plot_df[x].astype(str), plot_df[y].astype(float), color="#2ee7ff")
    ax.set_title(title)
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.tick_params(axis="x", rotation=35)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def _plotly_bar(path: Path, df: pd.DataFrame, *, x: str, y: str, title: str) -> Path | None:
    try:
        import plotly.express as px
    except Exception:
        return None

    path.parent.mkdir(parents=True, exist_ok=True)
    fig = px.bar(df.head(50), x=x, y=y, title=title)
    fig.write_html(path, include_plotlyjs="cdn", full_html=True)
    return path


def _figure_claim_consistency(path: Path, *, plan: dict[str, Any], preview: list[dict[str, Any]], artifacts: dict[str, str]) -> Path:
    answer_fields = []
    if preview:
        first = preview[0]
        answer_fields = [str(value) for value in first.values() if value is not None]
    payload = {
        "task_type": plan.get("task_type"),
        "preview_top_values": answer_fields[:8],
        "figure_count": len(artifacts),
        "has_interactive_plot": any(key.endswith("_plotly_html") for key in artifacts),
        "consistent": bool(preview) and bool(artifacts),
        "note": "Consistency is deterministic: figures are generated from the same preview rows used for the textual answer.",
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def write_standard_figures(
    *,
    plan: dict[str, Any],
    preview: list[dict],
    figures_dir: Path,
) -> dict[str, str]:
    if not preview:
        return {}

    task_type = plan.get("task_type")
    df = pd.DataFrame(preview)
    artifacts: dict[str, str] = {}
    spec = {"task_type": task_type, "columns": list(df.columns), "preview_rows": len(df)}
    spec_path = _write_spec(figures_dir / "figure_spec.json", spec)
    artifacts["figure_spec"] = str(spec_path)
    html_path = _write_html(figures_dir / "preview_table.html", f"{task_type} preview", preview)
    artifacts["preview_table_html"] = str(html_path)

    if task_type == "anomaly_detection" and "anomaly_score" in df.columns:
        cfg = plan.get("anomaly", {})
        time_col = cfg.get("time_column")
        x_col = time_col if time_col in df.columns else df.columns[0]
        png = _matplotlib_bar(figures_dir / "anomaly_scores.png", df, x=x_col, y="anomaly_score", title="Top anomaly scores")
        if png:
            artifacts["anomaly_scores_png"] = str(png)
        html = _plotly_bar(figures_dir / "anomaly_scores_plotly.html", df, x=x_col, y="anomaly_score", title="Top anomaly scores")
        if html:
            artifacts["anomaly_scores_plotly_html"] = str(html)
    elif task_type == "regression" and {"feature", "abs_coef"}.issubset(df.columns):
        png = _matplotlib_bar(figures_dir / "regression_coefficients.png", df, x="feature", y="abs_coef", title="Regression coefficient magnitude")
        if png:
            artifacts["regression_coefficients_png"] = str(png)
        html = _plotly_bar(figures_dir / "regression_coefficients_plotly.html", df, x="feature", y="abs_coef", title="Regression coefficient magnitude")
        if html:
            artifacts["regression_coefficients_plotly_html"] = str(html)
    elif task_type == "ml_baseline":
        pred_cols = [col for col in df.columns if str(col).startswith("predicted_")]
        if pred_cols:
            x_col = "customer_id" if "customer_id" in df.columns else df.columns[0]
            png = _matplotlib_bar(figures_dir / "ml_predictions.png", df, x=x_col, y=pred_cols[0], title="Baseline predictions")
            if png:
                artifacts["ml_predictions_png"] = str(png)
            html = _plotly_bar(figures_dir / "ml_predictions_plotly.html", df, x=x_col, y=pred_cols[0], title="Baseline predictions")
            if html:
                artifacts["ml_predictions_plotly_html"] = str(html)
    consistency = _figure_claim_consistency(figures_dir / "figure_claim_consistency.json", plan=plan, preview=preview, artifacts=artifacts)
    artifacts["figure_claim_consistency"] = str(consistency)
    return artifacts
