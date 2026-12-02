"""Groq provider (OpenAI-compatible chat completions API) using plain HTTPX: no SDK needed."""
from __future__ import annotations

import httpx

from app.ai.base import LLMError, LLMRateLimitError

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _error_detail(response: httpx.Response) -> str:
    """Groq's own explanation (e.g. 'model not found'). It never contains our API key."""
    try:
        return str(response.json()["error"]["message"])[:200]
    except (KeyError, TypeError, ValueError):
        return "no details provided"


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: str, model: str, timeout: float = 30.0, transport: httpx.AsyncBaseTransport | None = None):
        self._api_key, self._model, self._timeout, self._transport = api_key, model, timeout, transport

    async def generate_json(self, system: str, user: str) -> str:
        payload = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "max_tokens": 4096,  # reasoning models spend part of this on thinking
            "response_format": {"type": "json_object"},
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                response = await client.post(GROQ_URL, json=payload, headers={"Authorization": f"Bearer {self._api_key}"})
        except httpx.TimeoutException as exc:
            raise LLMError("The Groq request timed out.") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach Groq: {type(exc).__name__}") from exc

        if response.status_code == 429:
            raise LLMRateLimitError("Groq rate limit reached.")
        if response.status_code >= 400:
            raise LLMError(f"Groq returned HTTP {response.status_code}: {_error_detail(response)}")
        try:
            return response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError("Unexpected response format from Groq.") from exc