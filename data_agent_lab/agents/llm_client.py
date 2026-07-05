"""Optional LLM client interface.

The core project remains runnable without network access or API keys. Concrete
clients live behind this small protocol so the planner can be tested with fake
clients and upgraded to external LLMs only when explicitly configured.
"""

from __future__ import annotations

import os
from typing import Any, Protocol


class LLMClient(Protocol):
    def complete(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str: ...


class HeuristicLLMClient:
    """Placeholder when no external LLM is configured."""

    def complete(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str:
        raise NotImplementedError(
            "No LLM configured. Core MVP uses heuristic planner/SQL generation."
        )


class OpenAIResponsesLLMClient:
    """OpenAI/OpenAI-compatible adapter used by the optional LLM planner.

    Environment variables:
      OPENAI_API_KEY: API key for either official OpenAI or a compatible gateway.
      OPENAI_BASE_URL / DAL_LLM_BASE_URL: optional compatible API base URL.
      DAL_LLM_MODEL: model name.
      DAL_LLM_API_MODE: "responses", "chat", or "auto" (default).
    """

    def __init__(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        api_mode: str | None = None,
    ) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise RuntimeError(
                "OpenAI client is not installed. Install with `pip install -e \".[llm]\"`."
            ) from exc

        self.model = model or os.getenv("DAL_LLM_MODEL", "gpt-4o-mini")
        self.api_mode = (api_mode or os.getenv("DAL_LLM_API_MODE", "auto")).lower()
        resolved_base_url = base_url or os.getenv("DAL_LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL")
        self.base_url = resolved_base_url.rstrip("/") if resolved_base_url else None
        kwargs = {"api_key": api_key or os.getenv("OPENAI_API_KEY")}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        self.client = OpenAI(**kwargs)

    def complete(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str:
        if self.api_mode == "chat":
            return self._complete_chat(prompt, system=system, temperature=temperature)
        if self.api_mode == "responses":
            return self._complete_responses(prompt, system=system, temperature=temperature)
        try:
            return self._complete_responses(prompt, system=system, temperature=temperature)
        except Exception:
            return self._complete_chat(prompt, system=system, temperature=temperature)

    def _complete_responses(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str:
        response = self.client.responses.create(
            model=self.model,
            instructions=system or None,
            input=prompt,
            temperature=temperature,
        )
        text = _response_text(response)
        if not text:
            raise RuntimeError(
                _missing_text_message("OpenAI response", response, base_url=self.base_url)
            )
        return text

    def _complete_chat(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
        )
        text = _response_text(response)
        if not text:
            raise RuntimeError(
                _missing_text_message(
                    "OpenAI-compatible chat response",
                    response,
                    base_url=self.base_url,
                )
            )
        return text


def _response_text(response: object) -> str:
    """Extract assistant text across SDK response shapes."""

    output_text = _content_text(_field(response, "output_text"))
    if output_text.strip():
        return output_text

    chunks: list[str] = []
    for item in _as_list(_field(response, "output")):
        text = _content_text(_field(item, "content")) or _content_text(item)
        if text.strip():
            chunks.append(text)
    if chunks:
        return "\n".join(chunks)

    choices = _field(response, "choices")
    if choices:
        for choice in _as_list(choices):
            message = _field(choice, "message")
            for key in ("content", "reasoning_content"):
                text = _content_text(_field(message, key))
                if text.strip():
                    return text
            for key in ("text", "content"):
                text = _content_text(_field(choice, key))
                if text.strip():
                    return text
            delta_text = _content_text(_field(_field(choice, "delta"), "content"))
            if delta_text.strip():
                return delta_text

    for key in ("text", "content", "message"):
        text = _content_text(_field(response, key))
        if text.strip():
            return text

    return ""


def _field(value: Any, name: str, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _content_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        for key in ("text", "content", "value", "message", "delta"):
            text = _content_text(value.get(key))
            if text.strip():
                return text
        return ""
    if isinstance(value, (list, tuple)):
        parts = [_content_text(item) for item in value]
        return "\n".join(part for part in parts if part.strip())
    for key in ("text", "content", "value"):
        text = _content_text(getattr(value, key, None))
        if text.strip():
            return text
    return ""


def _missing_text_message(context: str, response: object, *, base_url: str | None = None) -> str:
    message = f"{context} did not contain text output; response_shape={_response_shape(response)}"
    if _looks_like_html(response):
        message += (
            "; hint=received HTML instead of API JSON. "
            "OPENAI_BASE_URL likely points to the web UI; use the provider API base URL, often ending in /v1."
        )
    elif base_url and not base_url.rstrip("/").endswith("/v1"):
        message += "; hint=check whether the provider requires an API path such as /v1 in OPENAI_BASE_URL."
    return message


def _looks_like_html(response: object) -> bool:
    if not isinstance(response, str):
        return False
    prefix = response.strip()[:200].lower()
    return prefix.startswith("<!doctype html") or prefix.startswith("<html") or "<html" in prefix


def _response_shape(response: object) -> str:
    if isinstance(response, str):
        kind = "html" if _looks_like_html(response) else "text"
        return f"str(len={len(response)}, looks_like={kind})"
    if isinstance(response, dict):
        keys = list(response.keys())[:12]
    else:
        keys = [
            name
            for name in ("output_text", "output", "choices", "text", "content", "message")
            if hasattr(response, name)
        ]
    details: list[str] = []
    choices = _as_list(_field(response, "choices"))
    if choices:
        first_choice = choices[0]
        message = _field(first_choice, "message")
        details.append(f"choices={len(choices)}")
        if message is not None:
            content = _field(message, "content")
            details.append(f"message={type(message).__name__}")
            details.append(f"message.content={type(content).__name__}")
    output = _as_list(_field(response, "output"))
    if output:
        details.append(f"output={len(output)}")
    suffix = f", {', '.join(details)}" if details else ""
    return f"{type(response).__name__}(fields={keys}{suffix})"
