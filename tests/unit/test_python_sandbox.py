import json

from data_agent_lab.tools.python_sandbox import run_python_sandbox


def test_python_sandbox_allows_pandas_and_blocks_os(tmp_path):
    ok = run_python_sandbox(
        "import pandas as pd\nx = pd.DataFrame({'a': [1, 2]})\nprint(len(x))",
        output_path=tmp_path / "ok.json",
    )
    assert ok.error is None
    assert ok.stdout.strip() == "2"
    assert ok.namespace_summary["x"] == "DataFrame(2, 1)"
    payload = json.loads((tmp_path / "ok.json").read_text(encoding="utf-8"))
    assert payload["error"] is None

    blocked = run_python_sandbox("import os\nprint(os.getcwd())")
    assert "blocked" in blocked.error
