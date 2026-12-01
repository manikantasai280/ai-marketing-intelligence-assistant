"""LLM provider interface. To add another provider (Gemini, Ollama...) implement `generate_json`."""
from __future__ import annotations

from typing import Protocol


class LLMError(Exception):
    """Generic LLM failure (network, HTTP error, bad response shape)."""


class LLMRateLimitError(LLMError):
    """The provider answered HTTP 429."""


class LLMProvider(Protocol):
    name: str

    async def generate_json(self, system: str, user: str) -> str:
        """Return the raw text of the model's JSON answer."""
        ...
