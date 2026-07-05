import os

from data_agent_lab.config import load_env_files, normalize_llm_base_url, normalize_llm_base_urls


def test_load_env_files_reads_project_env_without_overriding_existing(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "\n".join(
            [
                "# comment",
                "OPENAI_API_KEY=from-file",
                'DAL_LLM_MODEL="gpt-5.4-mini"',
                "export DAL_LLM_API_MODE=chat",
                "EXISTING=value-from-file",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("EXISTING", "value-from-env")

    loaded = load_env_files(tmp_path)

    assert loaded == [env_path]
    assert os.environ["OPENAI_API_KEY"] == "from-file"
    assert os.environ["DAL_LLM_MODEL"] == "gpt-5.4-mini"
    assert os.environ["DAL_LLM_API_MODE"] == "chat"
    assert os.environ["EXISTING"] == "value-from-env"


def test_normalize_llm_base_url_adds_v1_for_openrouter_icu():
    assert normalize_llm_base_url("https://openrouter.icu") == "https://openrouter.icu/v1"
    assert normalize_llm_base_url("https://rehdasu.cn/") == "https://rehdasu.cn/v1"
    assert normalize_llm_base_url("https://api.example.com/v1") == "https://api.example.com/v1"


def test_normalize_llm_base_urls_updates_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openrouter.icu")
    monkeypatch.setenv("DAL_LLM_BASE_URL", "https://rehdasu.cn")

    normalize_llm_base_urls()

    assert os.environ["OPENAI_BASE_URL"] == "https://openrouter.icu/v1"
    assert os.environ["DAL_LLM_BASE_URL"] == "https://rehdasu.cn/v1"
