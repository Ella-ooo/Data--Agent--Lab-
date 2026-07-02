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
    """Thin OpenAI Responses API adapter used by the optional LLM planner."""

    def __init__(self, *, model: str | None = None, api_key: str | None = None) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise RuntimeError(
                "OpenAI client is not installed. Install with `pip install -e \".[llm]\"`."
            ) from exc

        self.model = model or os.getenv("DAL_LLM_MODEL", "gpt-4o-mini")
        self.client = OpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"))

    def complete(self, prompt: str, *, system: str = "", temperature: float = 0.0) -> str:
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

    return ""
