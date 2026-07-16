from data_agent_lab.reporting.markdown import render_report


def test_render_report_includes_clarification_section():
    report = render_report(
        question="Find abnormal revenue changes by month.",
        plan={"task_type": "anomaly_detection", "aggregation_grain": "global", "tables": ["revenue"]},
        sql="select 1",
        answer="Top anomaly: month=2024-02",
        validation_log={"worst_severity": "warning", "checks": []},
        preview=[{"month": "2024-02", "anomaly_score": 2.1}],
        caveats=[],
        clarification={
            "needs_clarification": True,
            "prompts": [
                {
                    "id": "missing_time_column",
                    "question": "Which column should define the time period for this analysis?",
                    "reason": "The user requested a time-based analysis but no obvious time column was profiled.",
                }
            ],
            "assumptions": ["Using profiled schema and deterministic planning assumptions."],
        },
    )

    assert "## Clarification" in report
    assert "missing_time_column" in report
    assert "Which column should define the time period" in report
