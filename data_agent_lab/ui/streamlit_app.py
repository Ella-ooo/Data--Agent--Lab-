"""Streamlit workbench for Data-Agent-Lab."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:  # Streamlit is an optional UI dependency.
    import streamlit as st
except ModuleNotFoundError:  # pragma: no cover - exercised only without ui extra
    st = None

import pandas as pd

from data_agent_lab.agents.pipeline import AnalyzeResult, analyze
from data_agent_lab.config import RUNS_DIR


APP_CSS = """
<style>
:root {
  --dal-bg: #080b12;
  --dal-panel: #101725;
  --dal-panel-2: #121c2d;
  --dal-border: rgba(132, 184, 255, 0.18);
  --dal-text: #edf5ff;
  --dal-muted: #8ea4bd;
  --dal-cyan: #2ee7ff;
  --dal-green: #7cffb2;
  --dal-amber: #ffc857;
  --dal-red: #ff6b6b;
}
.stApp {
  color: var(--dal-text);
  background:
    radial-gradient(circle at 16% 8%, rgba(46, 231, 255, 0.18), transparent 34%),
    radial-gradient(circle at 82% 0%, rgba(124, 255, 178, 0.10), transparent 32%),
    linear-gradient(180deg, #080b12 0%, #0b1020 55%, #070a11 100%);
}
header[data-testid="stHeader"],
[data-testid="stToolbar"] {
  display: none;
}
.stApp > div:first-child {
  padding-top: 0;
}
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, rgba(13, 19, 33, 0.98), rgba(7, 10, 18, 0.98));
  border-right: 1px solid var(--dal-border);
}
[data-testid="stSidebar"] * {
  color: var(--dal-text);
}
.block-container {
  max-width: 1220px;
  padding-top: 2rem;
}
.dal-hero {
  border: 1px solid var(--dal-border);
  background: linear-gradient(135deg, rgba(16, 23, 37, 0.92), rgba(11, 19, 34, 0.78));
  border-radius: 10px;
  padding: 24px 26px;
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.35);
}
.dal-hero h1 {
  margin: 0 0 8px 0;
  color: var(--dal-text);
  font-size: 34px;
  line-height: 1.08;
  letter-spacing: 0;
}
.dal-hero p {
  margin: 0;
  color: var(--dal-muted);
  font-size: 15px;
  line-height: 1.55;
}
.dal-status-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 16px 0 22px;
}
.dal-status-card {
  border: 1px solid var(--dal-border);
  background: rgba(16, 23, 37, 0.74);
  border-radius: 8px;
  padding: 14px 16px;
}
.dal-status-card span {
  display: block;
  color: var(--dal-muted);
  font-size: 12px;
  margin-bottom: 6px;
}
.dal-status-card strong {
  color: var(--dal-text);
  font-size: 20px;
  line-height: 1.2;
}
.dal-workflow {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin: 12px 0 20px;
}
.dal-step {
  border: 1px solid rgba(46, 231, 255, 0.18);
  background: rgba(46, 231, 255, 0.06);
  border-radius: 8px;
  padding: 10px 12px;
  color: var(--dal-muted);
  font-size: 12px;
}
.dal-step strong {
  display: block;
  color: var(--dal-cyan);
  font-size: 13px;
  margin-bottom: 3px;
}
.dal-answer {
  border-left: 3px solid var(--dal-green);
  background: rgba(124, 255, 178, 0.08);
  padding: 14px 16px;
  border-radius: 8px;
  color: var(--dal-text);
  font-size: 15px;
  line-height: 1.55;
}
.dal-chip {
  display: inline-block;
  border: 1px solid rgba(46, 231, 255, 0.24);
  background: rgba(46, 231, 255, 0.07);
  color: var(--dal-cyan);
  border-radius: 999px;
  padding: 4px 10px;
  margin: 0 6px 6px 0;
  font-size: 12px;
}
.stTabs [data-baseweb="tab-list"] {
  gap: 8px;
}
.stTabs [data-baseweb="tab"] {
  border: 1px solid var(--dal-border);
  border-radius: 8px;
  background: rgba(16, 23, 37, 0.64);
  color: var(--dal-muted);
}
textarea,
input,
[role="combobox"] {
  color: #142033 !important;
}
button[kind="primary"] {
  background: linear-gradient(90deg, var(--dal-cyan), var(--dal-green)) !important;
  color: #061018 !important;
  border: 0 !important;
}
@media (max-width: 860px) {
  .dal-status-grid, .dal-workflow {
    grid-template-columns: 1fr 1fr;
  }
  .dal-hero h1 {
    font-size: 27px;
  }
}
</style>
"""


EXAMPLE_DATASETS = {
    "Revenue aggregation": Path("examples/csv_revenue/data"),
    "Multi-table join": Path("examples/multi_table"),
    "Kaggle churn risk": Path("examples/kaggle/customer-churn-risk/data"),
    "Kaggle churn classification": Path("examples/kaggle/churn-classification/data"),
    "S4 monthly anomaly": Path("tests/golden/monthly_anomaly/data"),
    "S4 grouped anomaly": Path("tests/golden/grouped_anomaly/data"),
    "S4 regression": Path("tests/golden/linear_regression_drivers/data"),
    "S4 dirty join": Path("tests/golden/dirty_join_normalized/data"),
}

EXAMPLE_QUESTIONS = {
    "Revenue aggregation": "What was Electronics revenue in 2024-02?",
    "Multi-table join": "What is total order amount by customer name?",
    "Kaggle churn risk": "Train a baseline model to predict churn risk and create a submission file.",
    "Kaggle churn classification": "Train a classification model to predict churned customers and create a submission file.",
    "S4 monthly anomaly": "Find abnormal revenue changes by month.",
    "S4 grouped anomaly": "Find abnormal revenue changes by month by segment.",
    "S4 regression": "Run regression and explain key drivers of sales.",
    "S4 dirty join": "What is total order amount by customer name?",
}


def validation_summary(validation_log: dict[str, Any]) -> dict[str, Any]:
    checks = validation_log.get("checks", [])
    failed = [c for c in checks if not c.get("passed")]
    return {
        "worst_severity": validation_log.get("worst_severity"),
        "passed": validation_log.get("passed"),
        "total_checks": len(checks),
        "failed_checks": len(failed),
        "warnings": sum(1 for c in failed if c.get("severity") == "warning"),
        "critical": sum(1 for c in failed if c.get("severity") == "critical"),
    }


def clarification_summary(clarification: dict[str, Any]) -> dict[str, Any]:
    prompts = clarification.get("prompts", [])
    assumptions = clarification.get("assumptions", [])
    return {
        "needs_clarification": bool(clarification.get("needs_clarification")),
        "prompt_count": len(prompts),
        "assumption_count": len(assumptions),
        "prompts": prompts,
        "assumptions": assumptions,
    }


def save_uploaded_csvs(uploaded_files: list[Any], base_dir: Path = RUNS_DIR) -> Path:
    upload_dir = base_dir / "streamlit_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / f"upload_{len(list(upload_dir.glob('upload_*'))) + 1:04d}"
    target.mkdir(parents=True, exist_ok=True)
    for file in uploaded_files:
        safe_name = Path(file.name).name
        (target / safe_name).write_bytes(file.getvalue())
    return target


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def render_shell() -> None:
    st.markdown(APP_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <section class="dal-hero">
          <h1>Data-Agent-Lab</h1>
          <p>Verification-native data agent console for CSV/SQL tasks, benchmark runs, anomaly diagnostics, regression evidence, and reproducible artifacts.</p>
        </section>
        <div class="dal-status-grid">
          <div class="dal-status-card"><span>Core golden</span><strong>10/10</strong></div>
          <div class="dal-status-card"><span>Negative gate</span><strong>1/1</strong></div>
          <div class="dal-status-card"><span>Kaggle demo</span><strong>4/4</strong></div>
          <div class="dal-status-card"><span>Artifacts</span><strong>Report + logs</strong></div>
        </div>
        <div class="dal-workflow">
          <div class="dal-step"><strong>01 Profile</strong>Catalog + schema</div>
          <div class="dal-step"><strong>02 Plan</strong>PSE contract</div>
          <div class="dal-step"><strong>03 Execute</strong>Read-only DuckDB</div>
          <div class="dal-step"><strong>04 Inspect</strong>Claim checks</div>
          <div class="dal-step"><strong>05 Package</strong>Replayable run</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_artifacts(result: AnalyzeResult) -> None:
    validation_path = result.run_root / "validation" / "validation_log.json"
    clarification_path = result.run_root / "validation" / "clarification.json"
    report_path = result.run_root / "report" / "report.md"
    sql_path = result.run_root / "code" / "queries.sql"
    result_csv = result.run_root / "outputs" / "result.csv"
    anomaly_diagnostics_path = result.run_root / "outputs" / "anomaly_diagnostics.json"
    artifact_manifest_path = result.run_root / "artifact_manifest.json"

    tab_result, tab_validation, tab_clarification, tab_code, tab_report, tab_artifacts = st.tabs(
        ["Result", "Validation", "Clarification", "Code", "Report", "Artifacts"]
    )

    with tab_result:
        if result_csv.exists():
            st.dataframe(pd.read_csv(result_csv), width="stretch")
        anomaly_diagnostics = load_json(anomaly_diagnostics_path)
        if anomaly_diagnostics:
            st.markdown("".join(f'<span class="dal-chip">{item}</span>' for item in anomaly_diagnostics.get("methods", [])), unsafe_allow_html=True)
            st.json(anomaly_diagnostics)

    with tab_validation:
        validation_log = load_json(validation_path)
        if validation_log:
            summary = validation_summary(validation_log)
            cols = st.columns(5)
            cols[0].metric("Worst", str(summary["worst_severity"]))
            cols[1].metric("Checks", summary["total_checks"])
            cols[2].metric("Failed", summary["failed_checks"])
            cols[3].metric("Warnings", summary["warnings"])
            cols[4].metric("Critical", summary["critical"])
            st.json(validation_log)

    with tab_clarification:
        clarification = load_json(clarification_path)
        if clarification:
            summary = clarification_summary(clarification)
            cols = st.columns(3)
            cols[0].metric("Needs", str(summary["needs_clarification"]))
            cols[1].metric("Prompts", summary["prompt_count"])
            cols[2].metric("Assumptions", summary["assumption_count"])
            if summary["prompts"]:
                for prompt in summary["prompts"]:
                    st.markdown(f"**{prompt.get('id')}**")
                    st.write(prompt.get("question"))
                    st.caption(prompt.get("reason"))
            if summary["assumptions"]:
                st.markdown("**Assumptions**")
                for assumption in summary["assumptions"]:
                    st.caption(assumption)
        else:
            st.caption("No clarification artifact was generated.")

    with tab_code:
        if sql_path.exists():
            st.code(sql_path.read_text(encoding="utf-8"), language="sql")

    with tab_report:
        if report_path.exists():
            st.markdown(report_path.read_text(encoding="utf-8"))

    with tab_artifacts:
        st.code(str(result.run_root))
        manifest = load_json(artifact_manifest_path)
        if manifest:
            st.json(manifest)


def main() -> None:
    if st is None:
        raise RuntimeError("Streamlit is not installed. Install with `pip install -e '.[ui]'`.")

    st.set_page_config(page_title="Data-Agent-Lab", layout="wide")
    render_shell()

    with st.sidebar:
        st.header("Run Control")
        source_mode = st.radio("Source", ["Example", "Local path", "Upload CSV"], horizontal=False)
        data_path: Path | None = None

        if source_mode == "Example":
            selected = st.selectbox("Dataset", list(EXAMPLE_DATASETS))
            data_path = EXAMPLE_DATASETS[selected]
            default_question = EXAMPLE_QUESTIONS[selected]
            st.caption(str(data_path))
        elif source_mode == "Local path":
            data_path = Path(st.text_input("Data path", value="examples/csv_revenue/data"))
            default_question = "What was Electronics revenue in 2024-02?"
        else:
            uploaded = st.file_uploader("CSV files", type=["csv"], accept_multiple_files=True)
            default_question = "What is the total revenue?"
            if uploaded:
                data_path = save_uploaded_csvs(uploaded)
                st.caption(f"Saved upload to {data_path}")

        runs_dir = Path(st.text_input("Runs dir", value=str(RUNS_DIR)))

    question = st.text_area("Question", value=default_question, height=90)

    if st.button("Run analysis", type="primary", disabled=data_path is None):
        if data_path is None or not data_path.exists():
            st.error(f"Path not found: {data_path}")
            return
        with st.spinner("Running verified analysis..."):
            result = analyze(question, data_path, runs_dir=runs_dir)
        if result.status == "completed":
            st.success(f"Completed · `{result.run_id}`")
        else:
            st.error(f"{result.status} · `{result.run_id}`")
        st.subheader("Answer")
        st.markdown(f'<div class="dal-answer">{result.answer}</div>', unsafe_allow_html=True)
        render_artifacts(result)


if __name__ == "__main__":
    main()
