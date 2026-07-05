"""Optional LLM client interface.

The core project remains runnable without network access or API keys. Concrete
clients live behind this small protocol so the planner can be tested with fake
clients and upgraded to external LLMs only when explicitly configured.
"""

from __future__ import annotations

import os
from typing import Protocol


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
        kwargs = {"api_key": api_key or os.getenv("OPENAI_API_KEY")}
        if resolved_base_url:
            kwargs["base_url"] = resolved_base_url.rstrip("/")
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
            raise RuntimeError("OpenAI response did not contain text output")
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
            raise RuntimeError("OpenAI-compatible chat response did not contain text output")
        return text


def _response_text(response: object) -> str:
    """Extract assistant text across SDK response shapes."""

    output_text = getattr(response, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    chunks: list[str] = []
    for item in getattr(response, "output", []) or []:
        for content in getattr(item, "content", []) or []:
            text = getattr(content, "text", None)
            if isinstance(text, str):
                chunks.append(text)
    if chunks:
        return "\n".join(chunks)

    choices = getattr(response, "choices", None)
    if choices:
        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None)
        if isinstance(content, str):
            return content
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return message["content"]
        if isinstance(choices[0], dict):
            msg = choices[0].get("message", {})
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                return msg["content"]

    return ""
