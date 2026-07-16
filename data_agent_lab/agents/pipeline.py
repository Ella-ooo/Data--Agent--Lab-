"""End-to-end analysis pipeline."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import duckdb

from data_agent_lab.agents.analyst import build_sql
from data_agent_lab.agents.llm_client import LLMClient
from data_agent_lab.agents.llm_planner import PlannerMode, plan_analysis
from data_agent_lab.catalog.schema import DataProfile
from data_agent_lab.catalog.ingestion import ingest
from data_agent_lab.catalog.profiler import profile
from data_agent_lab.reporting.figures import write_standard_figures
from data_agent_lab.reporting.markdown import render_report
from data_agent_lab.runtime.artifacts import RunContext
from data_agent_lab.runtime.reproducibility import write_reproducibility_artifacts
from data_agent_lab.tools.ml import run_tabular_baseline
from data_agent_lab.tools.python_sandbox import run_python_sandbox
from data_agent_lab.tools.sql import execute_sql
from data_agent_lab.tools.stats import run_linear_regression
from data_agent_lab.validation.anomaly_checks import build_anomaly_diagnostics, validate_anomaly_diagnostics
from data_agent_lab.validation.claim_checks import claim_validation, workflow_reexecution_check
from data_agent_lab.validation.clarification import build_clarification_diagnostics, validate_clarification_diagnostics
from data_agent_lab.validation.data_checks import validate_dataset, validate_join_loss, validate_plan_to_code, validate_query_result
from data_agent_lab.validation.evaluator_writer import write_evaluator
from data_agent_lab.validation.inspectors import build_blind_inspection, validate_blind_inspection
from data_agent_lab.validation.ml_checks import validate_ml_baseline
from data_agent_lab.validation.plan_semantics import verify_plan_semantics
from data_agent_lab.validation.schema_linking import build_schema_linking_diagnostics
from data_agent_lab.validation.stats_checks import validate_regression_diagnostics
from data_agent_lab.validation.types import Severity, ValidationCheck, checks_to_log, worst_severity


MAX_REVISIONS = 3
OrchestratorMode = Literal["sync", "graph", "auto"]
GateDecision = Literal["report", "failed", "blocked"]


@dataclass
class AnalyzeResult:
    run_id: str
    run_root: Path
    answer: str
    status: str
    validation_passed: bool
    plan: dict[str, Any]
    sql: str


def _format_answer(plan: dict[str, Any], preview: list[dict]) -> str:
    if plan.get("task_type") == "data_quality":
        if plan.get("answer_template"):
            return str(plan["answer_template"])
        if preview:
            return str(preview[0].get("column", preview[0]))
    if not preview:
        return ""
    if plan.get("task_type") == "regression":
        row = preview[0]
        feature = row.get("feature", "unknown")
        coef = row.get("coef")
        pvalue = row.get("pvalue")
        vif = row.get("vif")
        return f"Top driver: {feature} (coef={coef}, pvalue={pvalue}, vif={vif})"
    if plan.get("task_type") == "anomaly_detection":
        row = preview[0]
        cfg = plan.get("anomaly", {})
        time_col = cfg.get("time_column", "time")
        metric = cfg.get("metric", "metric")
        group_bits = [f"{col}={row.get(col)}" for col in cfg.get("group_by", []) if col in row]
        subject = ", ".join([*group_bits, f"{time_col}={row.get(time_col)}"])
        return (
            f"Top anomaly: {subject} "
            f"({metric}={row.get(metric)}, previous_value={row.get('previous_value')}, "
            f"abs_change={row.get('abs_change')}, percent_change={row.get('percent_change')}, "
            f"rolling_mean={row.get('rolling_mean')}, z_score={row.get('z_score')}, "
            f"anomaly_score={row.get('anomaly_score')})"
        )
    if plan.get("task_type") == "ml_baseline":
        row = preview[0]
        cfg = plan.get("ml", {})
        target = cfg.get("target", "target")
        pred_col = f"predicted_{target}"
        problem_type = cfg.get("problem_type", "tabular")
        return f"Baseline submission generated ({problem_type}, {pred_col}={row.get(pred_col)}, rows={len(preview)} previewed)"
    row = preview[0]
    if len(row) == 1:
        return str(next(iter(row.values())))
    # Prefer numeric total columns
    for key, val in row.items():
        if str(key).startswith("total_"):
            return str(val)
    return str(row)


@dataclass
class PipelineState:
    question: str
    data_path: Path
    runs_dir: Path | None = None
    planner_mode: PlannerMode = "heuristic"
    llm_client: LLMClient | None = None
    orchestration: str = "sync"
    ctx: RunContext | None = None
    conn: duckdb.DuckDBPyConnection | None = None
    data_profile: DataProfile | None = None
    all_checks: list[ValidationCheck] = field(default_factory=list)
    plan: dict[str, Any] = field(default_factory=dict)
    sql: str = ""
    result_preview: list[dict] = field(default_factory=list)
    exec_error: str | None = None
    planning_error: str | None = None
    clarification: dict[str, Any] = field(default_factory=dict)
    started: float = 0.0
    answer: str = ""
    status: str = ""
    validation_log: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)
    gate_decision: GateDecision = "report"


def _record_node(state: PipelineState, node: str, **details: Any) -> None:
    event = {"node": node, "status": "completed", "details": details}
    state.trace.append(event)
    if state.ctx:
        state.ctx.append_ledger(
            {
                "event": "orchestration_node",
                "node": node,
                "orchestrator": state.orchestration,
                **details,
            }
        )
        state.ctx.write_checkpoint(node, _checkpoint_payload(state, node, details))


def _checkpoint_payload(state: PipelineState, node: str, details: dict[str, Any]) -> dict[str, Any]:
    worst = worst_severity(state.all_checks).value if state.all_checks else None
    return {
        "node": node,
        "details": details,
        "question": state.question,
        "data_path": str(state.data_path),
        "planner_mode": state.planner_mode,
        "orchestrator": state.orchestration,
        "plan_task_type": state.plan.get("task_type"),
        "planner_source": state.plan.get("planner_source"),
        "sql_present": bool(state.sql),
        "result_preview_rows": len(state.result_preview),
        "check_count": len(state.all_checks),
        "worst_severity": worst,
        "gate_decision": state.gate_decision,
        "status": state.status,
        "exec_error": state.exec_error,
        "planning_error": state.planning_error,
    }


def initialize_run_state(state: PipelineState) -> PipelineState:
    state.started = time.perf_counter()
    ctx = RunContext.create(state.runs_dir)
    ctx.metadata["orchestrator"] = state.orchestration
    ctx.write_text("input/question.txt", state.question)
    ctx.write_json(
        "input/data_manifest.json",
        {
            "data_path": str(state.data_path.resolve()),
            "planner_mode": state.planner_mode,
            "orchestrator": state.orchestration,
        },
    )
    ctx.append_ledger(
        {
            "event": "run_start",
            "question": state.question,
            "orchestrator": state.orchestration,
        }
    )
    state.ctx = ctx
    _record_node(state, "initialize", run_id=ctx.run_id)
    return state


def profile_run_state(state: PipelineState) -> PipelineState:
    if state.ctx is None:
        raise RuntimeError("Run context is not initialized")

    conn, catalog = ingest(state.data_path)
    data_profile = profile(conn, catalog)
    state.ctx.write_json("catalog/catalog.json", catalog.to_dict())
    state.ctx.write_json("catalog/profile.json", data_profile.to_dict())
    state.ctx.write_json("catalog/schema_linking.json", build_schema_linking_diagnostics(data_profile, conn))
    state.ctx.append_ledger({"event": "profiled", "fingerprint": catalog.fingerprint})

    state.conn = conn
    state.data_profile = data_profile
    state.all_checks = list(validate_dataset(data_profile))
    _record_node(
        state,
        "profile",
        fingerprint=catalog.fingerprint,
        table_count=len(data_profile.tables),
    )
    return state


def plan_and_execute_state(state: PipelineState) -> PipelineState:
    if state.ctx is None or state.conn is None or state.data_profile is None:
        raise RuntimeError("Run state must be profiled before planning")

    ctx = state.ctx
    conn = state.conn
    data_profile = state.data_profile
    revision = 0

    while revision <= MAX_REVISIONS:
        planning = plan_analysis(
            state.question,
            data_profile,
            mode=state.planner_mode,
            llm_client=state.llm_client,
        )
        state.plan = planning.plan
        state.plan["planner_source"] = planning.source
        if revision > 0 and state.plan.get("aggregation_grain") == "nested_average":
            state.plan["aggregation_grain"] = "global"

        ctx.write_json(f"plan/plan.v{revision + 1}.json", state.plan)
        ctx.write_json(f"plan/planner_checks.v{revision + 1}.json", checks_to_log(planning.checks))
        state.all_checks.extend(planning.checks)
        if worst_severity(planning.checks) in {Severity.ERROR, Severity.CRITICAL}:
            state.planning_error = "Planner output failed validation"
            revision += 1
            ctx.revision_count = revision
            continue

        pse_checks = verify_plan_semantics(state.plan)
        ctx.write_json("plan/plan_semantics.json", checks_to_log(pse_checks))
        state.all_checks.extend(pse_checks)

        clarification = build_clarification_diagnostics(state.question, data_profile, state.plan)
        state.clarification = clarification
        ctx.write_json("validation/clarification.json", clarification)
        state.all_checks.extend(validate_clarification_diagnostics(clarification))

        if worst_severity(pse_checks) in {Severity.ERROR, Severity.CRITICAL}:
            state.planning_error = "Plan semantics failed validation"
            revision += 1
            ctx.revision_count = revision
            continue

        state.planning_error = None

        if state.plan.get("task_type") == "regression":
            cfg = state.plan.get("regression", {})
            state.sql = f"-- statsmodels OLS regression on {state.plan['tables'][0]}"
            ctx.write_text("code/queries.sql", state.sql + "\n")
            reg_result = run_linear_regression(
                conn,
                table=state.plan["tables"][0],
                target=cfg.get("target"),
                features=cfg.get("features", []),
                output_csv=ctx.path("outputs/result.csv"),
            )
            if reg_result.error:
                state.exec_error = reg_result.error
                revision += 1
                ctx.revision_count = revision
                continue
            ctx.write_json("outputs/regression_diagnostics.json", reg_result.diagnostics)
            state.all_checks.extend(validate_regression_diagnostics(reg_result.diagnostics, reg_result.preview))
            state.result_preview = reg_result.preview
            ctx.write_json("outputs/figure_manifest.json", write_standard_figures(plan=state.plan, preview=state.result_preview, figures_dir=ctx.path("outputs/figures")))
            break

        if state.plan.get("task_type") == "ml_baseline":
            cfg = state.plan.get("ml", {})
            state.sql = f"-- pandas tabular baseline on {state.plan['tables'][0]}"
            ctx.write_text("code/queries.sql", state.sql + "\n")
            ctx.write_text(
                "code/model.py",
                (
                    "# Reproducible baseline model plan\n"
                    f"TABLE = {state.plan['tables'][0]!r}\n"
                    f"TARGET = {cfg.get('target')!r}\n"
                    f"ID_COLUMN = {cfg.get('id_column')!r}\n"
                    f"FEATURES = {cfg.get('features', [])!r}\n"
                    "STRATEGY = 'sklearn_pipeline_with_numeric_fallback'\n"
                ),
            )
            ml_result = run_tabular_baseline(
                conn,
                table=state.plan["tables"][0],
                target=cfg.get("target"),
                id_col=cfg.get("id_column"),
                output_csv=ctx.path("outputs/submission.csv"),
                metrics_json=ctx.path("outputs/ml_metrics.json"),
                feature_importance_csv=ctx.path("outputs/feature_importance.csv"),
            )
            if ml_result.error:
                state.exec_error = ml_result.error
                revision += 1
                ctx.revision_count = revision
                continue
            state.plan.setdefault("ml", {})["problem_type"] = ml_result.metrics.get("problem_type")
            state.plan.setdefault("ml", {})["engine"] = ml_result.metrics.get("engine")
            if ml_result.output_csv:
                ctx.path("outputs/result.csv").write_text(
                    ml_result.output_csv.read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                sandbox = run_python_sandbox(
                    (
                        "submission = pd.DataFrame(SUBMISSION_ROWS)\n"
                        "prediction_columns = [c for c in submission.columns if c.startswith('predicted_')]\n"
                        "row_count = len(submission)\n"
                        "prediction_mean = float(submission[prediction_columns[0]].mean()) if prediction_columns else None\n"
                        "print(f'validated submission rows={row_count}')\n"
                    ),
                    globals_extra={"SUBMISSION_ROWS": ml_result.preview},
                    output_path=ctx.path("outputs/python_sandbox_log.json"),
                )
                if sandbox.error:
                    state.exec_error = sandbox.error
                    revision += 1
                    ctx.revision_count = revision
                    continue
            state.all_checks.extend(validate_ml_baseline(ml_result.metrics, ml_result.preview, output_csv=ml_result.output_csv))
            state.result_preview = ml_result.preview
            ctx.write_json("outputs/figure_manifest.json", write_standard_figures(plan=state.plan, preview=state.result_preview, figures_dir=ctx.path("outputs/figures")))
            break

        state.sql = build_sql(state.plan)
        ctx.write_text("code/queries.sql", state.sql + "\n")
        state.all_checks.extend(validate_plan_to_code(state.plan, state.sql))
        state.all_checks.extend(validate_join_loss(conn, state.plan))
        state.all_checks.extend(workflow_reexecution_check(state.plan, state.sql))

        sql_result = execute_sql(conn, state.sql, ctx.path("outputs/result.csv"))
        if sql_result.error:
            state.exec_error = sql_result.error
            state.all_checks.extend(validate_query_result(state.plan, sql_result))
            revision += 1
            ctx.revision_count = revision
            continue

        state.all_checks.extend(validate_query_result(state.plan, sql_result))
        if state.plan.get("task_type") == "anomaly_detection":
            diagnostics = build_anomaly_diagnostics(
                state.plan,
                sql_result.preview,
                row_count=sql_result.row_count,
            )
            ctx.write_json("outputs/anomaly_diagnostics.json", diagnostics)
            state.all_checks.extend(validate_anomaly_diagnostics(diagnostics))
        state.result_preview = sql_result.preview
        ctx.write_json("outputs/figure_manifest.json", write_standard_figures(plan=state.plan, preview=state.result_preview, figures_dir=ctx.path("outputs/figures")))
        if worst_severity(state.all_checks) in {Severity.ERROR, Severity.CRITICAL}:
            revision += 1
            ctx.revision_count = revision
            continue
        break

    _record_node(
        state,
        "plan_execute",
        revision_count=ctx.revision_count,
        task_type=state.plan.get("task_type"),
        planner_source=state.plan.get("planner_source"),
    )
    return state


def validation_gate_state(state: PipelineState) -> PipelineState:
    worst = worst_severity(state.all_checks)
    if worst == Severity.CRITICAL:
        state.gate_decision = "blocked"
    elif worst == Severity.ERROR or state.exec_error or state.planning_error:
        state.gate_decision = "failed"
    else:
        state.gate_decision = "report"

    _record_node(
        state,
        "validation_gate",
        decision=state.gate_decision,
        worst_severity=worst.value,
        exec_error=bool(state.exec_error),
        planning_error=bool(state.planning_error),
    )
    return state


def inspect_claim_state(state: PipelineState) -> PipelineState:
    if state.ctx is None:
        raise RuntimeError("Run context is not initialized")
    state.answer = _format_answer(state.plan, state.result_preview)
    evidence = {"result_preview": state.result_preview, "sql": state.sql}
    state.all_checks.extend(claim_validation(state.answer, evidence))
    provisional_log = checks_to_log(state.all_checks)
    inspection = build_blind_inspection(
        question=state.question,
        plan=state.plan,
        sql=state.sql,
        preview=state.result_preview,
        answer=state.answer,
        validation_log=provisional_log,
    )
    state.ctx.write_json("validation/blind_inspector.json", inspection)
    state.all_checks.extend(validate_blind_inspection(inspection))
    _record_node(
        state,
        "inspect_claim",
        has_answer=bool(state.answer),
        preview_rows=len(state.result_preview),
    )
    return state


def finalize_run_state(state: PipelineState) -> PipelineState:
    if state.ctx is None:
        raise RuntimeError("Run context is not initialized")

    ctx = state.ctx
    ctx.write_json("plan/plan.final.json", state.plan)
    state.validation_log = checks_to_log(state.all_checks)
    ctx.write_json("validation/validation_log.json", state.validation_log)
    caveats = [c.message for c in state.all_checks if not c.passed and c.severity == Severity.WARNING]
    report = render_report(
        question=state.question,
        plan=state.plan,
        sql=state.sql,
        answer=state.answer,
        validation_log=state.validation_log,
        preview=state.result_preview,
        caveats=caveats,
        clarification=state.clarification,
    )
    ctx.write_text("report/report.md", report)
    from data_agent_lab.reporting.html import render_html_report

    ctx.write_text("report/report.html", render_html_report(report))
    write_evaluator(ctx.root, state.plan, state.validation_log.get("checks", []))
    write_reproducibility_artifacts(
        ctx.root,
        question=state.question,
        data_path=state.data_path,
        planner_mode=state.planner_mode,
        orchestrator=state.orchestration,
    )

    if state.gate_decision == "blocked":
        state.status = "failed"
        state.answer = f"[BLOCKED: critical validation failure] {state.answer}"
    elif state.gate_decision == "failed":
        state.status = "failed"
        state.answer = f"[FAILED: validation error] {state.answer}"
    else:
        state.status = "completed"

    _record_node(state, "finalize_report", status=state.status, gate_decision=state.gate_decision)
    ctx.write_json(
        "orchestration/trace.json",
        {"orchestrator": state.orchestration, "nodes": state.trace},
    )
    ctx.append_ledger({"event": "completed", "status": state.status, "answer": state.answer})
    ctx.finalize_meta(
        runtime_ms=int((time.perf_counter() - state.started) * 1000),
        agent="heuristic-v1",
        status=state.status,
        gate_decision=state.gate_decision,
        exec_error=state.exec_error or state.planning_error,
    )
    ctx.append_ledger({"event": "artifact_manifest_written", "path": str(ctx.path("artifact_manifest.json"))})
    ctx.write_artifact_manifest()
    return state


def close_run_state(state: PipelineState) -> PipelineState:
    if state.conn is not None:
        state.conn.close()
        state.conn = None
    return state


def result_from_state(state: PipelineState) -> AnalyzeResult:
    if state.ctx is None:
        raise RuntimeError("Run context is not initialized")
    return AnalyzeResult(
        run_id=state.ctx.run_id,
        run_root=state.ctx.root,
        answer=state.answer,
        status=state.status,
        validation_passed=state.validation_log.get("passed", False),
        plan=state.plan,
        sql=state.sql,
    )


class AnalyzePipeline:
    def run(
        self,
        question: str,
        data_path: Path,
        runs_dir: Path | None = None,
        *,
        planner_mode: PlannerMode = "heuristic",
        llm_client: LLMClient | None = None,
    ) -> AnalyzeResult:
        state = PipelineState(
            question=question,
            data_path=data_path,
            runs_dir=runs_dir,
            planner_mode=planner_mode,
            llm_client=llm_client,
            orchestration="sync",
        )
        try:
            for node in (
                initialize_run_state,
                profile_run_state,
                plan_and_execute_state,
                inspect_claim_state,
                validation_gate_state,
                finalize_run_state,
            ):
                state = node(state)
            return result_from_state(state)
        finally:
            close_run_state(state)


def analyze(
    question: str,
    data_sources: str | Path | list[str | Path],
    runs_dir: Path | None = None,
    *,
    planner_mode: PlannerMode = "heuristic",
    llm_client: LLMClient | None = None,
    orchestrator: OrchestratorMode = "sync",
) -> AnalyzeResult:
    if isinstance(data_sources, list):
        data_path = Path(data_sources[0])
    else:
        data_path = Path(data_sources)

    if orchestrator in {"graph", "auto"}:
        try:
            from data_agent_lab.agents.graph_pipeline import GraphAnalyzePipeline

            return GraphAnalyzePipeline().run(
                question,
                data_path,
                runs_dir=runs_dir,
                planner_mode=planner_mode,
                llm_client=llm_client,
            )
        except RuntimeError:
            if orchestrator == "graph":
                raise

    return AnalyzePipeline().run(
        question,
        data_path,
        runs_dir=runs_dir,
        planner_mode=planner_mode,
        llm_client=llm_client,
    )
