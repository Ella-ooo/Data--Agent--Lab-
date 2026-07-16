from data_agent_lab.ui.streamlit_app import APP_CSS, EXAMPLE_DATASETS, EXAMPLE_QUESTIONS, clarification_summary, save_uploaded_csvs, validation_summary


class Upload:
    def __init__(self, name: str, content: bytes) -> None:
        self.name = name
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


def test_validation_summary_counts_failed_checks():
    summary = validation_summary(
        {
            "worst_severity": "critical",
            "passed": False,
            "checks": [
                {"name": "a", "passed": True, "severity": "info"},
                {"name": "b", "passed": False, "severity": "warning"},
                {"name": "c", "passed": False, "severity": "critical"},
            ],
        }
    )

    assert summary["total_checks"] == 3
    assert summary["failed_checks"] == 2
    assert summary["warnings"] == 1
    assert summary["critical"] == 1


def test_clarification_summary_counts_prompts():
    summary = clarification_summary(
        {
            "needs_clarification": True,
            "prompts": [
                {"id": "missing_time_column", "question": "Which column?", "reason": "No time column"},
                {"id": "missing_ml_target", "question": "Which target?", "reason": "No target"},
            ],
            "assumptions": ["Using profiled schema."],
        }
    )

    assert summary["needs_clarification"] is True
    assert summary["prompt_count"] == 2
    assert summary["assumption_count"] == 1
    assert summary["prompts"][0]["id"] == "missing_time_column"


def test_save_uploaded_csvs_writes_files(tmp_path):
    target = save_uploaded_csvs(
        [Upload("../unsafe.csv", b"x\n1\n"), Upload("safe.csv", b"y\n2\n")],
        base_dir=tmp_path,
    )

    assert (target / "unsafe.csv").read_bytes() == b"x\n1\n"
    assert (target / "safe.csv").read_bytes() == b"y\n2\n"


def test_streamlit_demo_includes_kaggle_console_example():
    assert "Kaggle churn risk" in EXAMPLE_DATASETS
    assert EXAMPLE_DATASETS["Kaggle churn risk"].as_posix().endswith("examples/kaggle/customer-churn-risk/data")
    assert "baseline model" in EXAMPLE_QUESTIONS["Kaggle churn risk"]
    assert ".dal-hero" in APP_CSS
    assert "--dal-cyan" in APP_CSS
