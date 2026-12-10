"""HttpLlmPlanner: an OpenAI-compatible chat completions client on httpx, with no new dependency.

The caller names the HTTPS endpoint, the model and the key. The library holds no model name and
reads no environment or dotenv file. The key goes into one request header. It is not part of
``repr``, errors, logs or anything this module returns.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

import httpx
from ramen_foundry.core.scrub import scrub

from .planner import PlannerError, PlannerReply, PlannerRequest

__all__ = ["HttpLlmPlanner", "validate_endpoint"]

MAX_ERROR_CHARS = 200


def validate_endpoint(url: str) -> str:
    """``url`` when it is an HTTPS URL with a host and no embedded credentials, else ``ValueError``."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("the planner endpoint must be an https URL with a host and no credentials")
    return url


class HttpLlmPlanner:
    """Send one system and one user message, ask for a JSON object, and return the text and token counts."""

    def __init__(
        self,
        url: str,
        model: str,
        api_key: str,
        *,
        temperature: float | None = 0.0,
        json_mode: bool = True,
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("a model name is required")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("an API key is required")
        self._url = validate_endpoint(url)
        self._model = model.strip()
        self._key = api_key.strip()
        self._temperature = temperature
        self._json_mode = json_mode
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def __repr__(self) -> str:
        return f"HttpLlmPlanner(host={urlsplit(self._url).hostname!r}, model={self._model!r})"

    def close(self) -> None:
        self._client.close()

    def _body(self, request: PlannerRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
        }
        if self._temperature is not None:
            body["temperature"] = self._temperature
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def _problem(self, response: httpx.Response) -> str:
        detail = ""
        try:
            error = response.json().get("error")
            detail = str(error.get("message") if isinstance(error, dict) else error or "")
        except (ValueError, AttributeError):
            detail = ""
        text = f"HTTP {response.status_code} {scrub(detail, (self._key,))}".strip()
        return text[:MAX_ERROR_CHARS]

    def plan(self, request: PlannerRequest) -> PlannerReply:
        started = time.perf_counter()
        try:
            response = self._client.post(
                self._url,
                json=self._body(request),
                headers={"Authorization": f"Bearer {self._key}"},
            )
        except httpx.HTTPError as error:
            raise PlannerError(f"the planner request failed ({type(error).__name__})") from None
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not response.is_success:
            raise PlannerError(self._problem(response))
        try:
            data = response.json()
            message = data["choices"][0]["message"]
            content = message.get("content")
            usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise PlannerError("the planner response had an unexpected shape") from None
        text = content if isinstance(content, str) else ""  # a refusal carries no content
        return PlannerReply(
            text=text,
            latency_ms=elapsed_ms,
            prompt_tokens=usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None,
            completion_tokens=usage.get("completion_tokens")
            if isinstance(usage.get("completion_tokens"), int)
            else None,
        )
