"""LangGraph orchestration for the analysis pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from data_agent_lab.agents.llm_client import LLMClient
from data_agent_lab.agents.llm_planner import PlannerMode
from data_agent_lab.agents.pipeline import (
    AnalyzeResult,
    PipelineState,
    close_run_state,
    finalize_run_state,
    initialize_run_state,
    inspect_claim_state,
    plan_and_execute_state,
    profile_run_state,
    result_from_state,
    validation_gate_state,
)


class GraphState(TypedDict):
    pipeline: PipelineState


def _require_langgraph():
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:  # pragma: no cover - exercised when optional extra is absent
        raise RuntimeError(
            "LangGraph is not installed. Install with `pip install -e \".[graph]\"`."
        ) from exc
    return END, START, StateGraph


def build_analysis_graph():
    END, START, StateGraph = _require_langgraph()

    def initialize_node(state: GraphState) -> GraphState:
        return {"pipeline": initialize_run_state(state["pipeline"])}

    def profile_node(state: GraphState) -> GraphState:
        return {"pipeline": profile_run_state(state["pipeline"])}

    def plan_execute_node(state: GraphState) -> GraphState:
        return {"pipeline": plan_and_execute_state(state["pipeline"])}

    def inspect_claim_node(state: GraphState) -> GraphState:
        return {"pipeline": inspect_claim_state(state["pipeline"])}

    def validation_gate_node(state: GraphState) -> GraphState:
        return {"pipeline": validation_gate_state(state["pipeline"])}

    def route_after_gate(state: GraphState) -> str:
        return state["pipeline"].gate_decision

    def finalize_node(state: GraphState) -> GraphState:
        return {"pipeline": finalize_run_state(state["pipeline"])}

    builder = StateGraph(GraphState)
    builder.add_node("initialize", initialize_node)
    builder.add_node("profile", profile_node)
    builder.add_node("plan_execute", plan_execute_node)
    builder.add_node("inspect_claim", inspect_claim_node)
    builder.add_node("validation_gate", validation_gate_node)
    builder.add_node("finalize", finalize_node)
    builder.add_edge(START, "initialize")
    builder.add_edge("initialize", "profile")
    builder.add_edge("profile", "plan_execute")
    builder.add_edge("plan_execute", "inspect_claim")
    builder.add_edge("inspect_claim", "validation_gate")
    builder.add_conditional_edges(
        "validation_gate",
        route_after_gate,
        {
            "report": "finalize",
            "failed": "finalize",
            "blocked": "finalize",
        },
    )
    builder.add_edge("finalize", END)
    return builder.compile()


class GraphAnalyzePipeline:
    """Analyze pipeline executed through LangGraph nodes."""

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
            orchestration="graph",
        )
        final_state = state
        try:
            graph = build_analysis_graph()
            output = graph.invoke({"pipeline": state})
            final_state = output["pipeline"]
            return result_from_state(final_state)
        finally:
            close_run_state(final_state)
