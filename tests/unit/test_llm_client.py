from types import SimpleNamespace

from data_agent_lab.agents.llm_client import OpenAIResponsesLLMClient, _response_text


def test_response_text_reads_chat_completion_shape():
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content='{"ok": true}')
            )
        ]
    )

    assert _response_text(response) == '{"ok": true}'


def test_response_text_reads_list_content_parts():
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=[
                        {"type": "text", "text": '{"ok":'},
                        {"type": "text", "text": " true}"},
                    ]
                )
            )
        ]
    )

    assert _response_text(response) == '{"ok":\n true}'


def test_response_text_reads_choice_text_fallback():
    response = {"choices": [{"text": '{"fallback": true}'}]}

    assert _response_text(response) == '{"fallback": true}'


def test_openai_compatible_chat_mode_uses_base_url(monkeypatch):
    captured = {}

    class FakeChatCompletions:
        def create(self, **kwargs):
            captured["chat_kwargs"] = kwargs
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(message=SimpleNamespace(content='{"version": 1}'))
                ]
            )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["client_kwargs"] = kwargs
            self.chat = SimpleNamespace(completions=FakeChatCompletions())

    monkeypatch.setitem(__import__("sys").modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.example.com/v1/")
    monkeypatch.setenv("DAL_LLM_MODEL", "gpt-compatible")
    monkeypatch.setenv("DAL_LLM_API_MODE", "chat")

    client = OpenAIResponsesLLMClient()
    text = client.complete("prompt", system="system", temperature=0)

    assert text == '{"version": 1}'
    assert captured["client_kwargs"]["api_key"] == "sk-test"
    assert captured["client_kwargs"]["base_url"] == "https://api.example.com/v1"
    assert captured["chat_kwargs"]["model"] == "gpt-compatible"
    assert captured["chat_kwargs"]["messages"][0]["role"] == "system"
