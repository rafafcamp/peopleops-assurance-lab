"""Small Groq HTTPS client shared by PeopleOps Assurance Lab's supervised AI providers."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from copy import deepcopy
from typing import Any

from pydantic import BaseModel


DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_USER_AGENT = "PeopleOps-Assurance-Lab/1.0"
MAX_RATE_LIMIT_RETRIES = 1
MAX_RATE_LIMIT_WAIT_SECONDS = 60.0


class GroqServiceError(RuntimeError):
    """Safe boundary error that never exposes credentials or provider response bodies."""


def _http_error_message(status: int) -> str:
    """Translate provider status codes without exposing response bodies or credentials."""
    if status == 401:
        return "Groq rejected the API key. Create a new Groq key and restart the app."
    if status == 403:
        return (
            "Groq blocked the request. Check project permissions and model access, "
            "then try again."
        )
    if status == 429:
        return "Groq's usage limit was reached. Wait for the free-tier limit to reset."
    if status in {400, 404, 422}:
        return "Groq rejected the model or request format. Check the configured model."
    if status >= 500:
        return "Groq is temporarily unavailable. Try again shortly."
    return "Groq could not complete the request. Try again or check Groq project access."


def _duration_seconds(value: str) -> float | None:
    """Parse Groq's decimal-second or minute/second duration text."""
    cleaned = value.strip().lower()
    try:
        return float(cleaned)
    except ValueError:
        match = re.fullmatch(
            r"(?:(?P<minutes>\d+(?:\.\d+)?)m)?(?:(?P<seconds>\d+(?:\.\d+)?)s)?",
            cleaned,
        )
        if not match:
            return None
        return float(match.group("minutes") or 0) * 60 + float(
            match.group("seconds") or 0
        )


def _rate_limit_delay(error: urllib.error.HTTPError) -> float:
    """Return a bounded provider-requested wait for the free-tier token window."""
    try:
        provider_error = json.loads((error.read() or b"").decode()).get("error", {})
        message = str(provider_error.get("message", ""))
        requested_wait = re.search(
            r"try again in (?P<duration>[0-9.]+(?:m[0-9.]+s|[ms])?)",
            message,
            flags=re.I,
        )
        seconds = (
            _duration_seconds(requested_wait.group("duration"))
            if requested_wait
            else None
        )
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
        seconds = None
    if seconds is None:
        header_value = str(
            error.headers.get("Retry-After")
            or error.headers.get("x-ratelimit-reset-tokens")
            or "30"
        )
        seconds = _duration_seconds(header_value) or 30.0
    return min(max(seconds + 0.5, 0.5), MAX_RATE_LIMIT_WAIT_SECONDS)


def strict_schema(model_type: type[BaseModel]) -> dict[str, Any]:
    """Adapt Pydantic JSON Schema to Groq strict-output requirements."""
    schema = deepcopy(model_type.model_json_schema())

    def require_object_properties(value: Any) -> None:
        if isinstance(value, dict):
            if value.get("type") == "object" and "properties" in value:
                value["required"] = list(value["properties"])
                value["additionalProperties"] = False
            for nested in value.values():
                require_object_properties(nested)
        elif isinstance(value, list):
            for nested in value:
                require_object_properties(nested)

    require_object_properties(schema)
    return schema


def groq_chat_completion(
    *,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    response_model: type[BaseModel] | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Return one assistant message from Groq using bounded, explicit options."""
    if not api_key.strip():
        raise GroqServiceError("The Groq API key is not configured.")
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if response_model is not None:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": response_model.__name__.lower(),
                "strict": True,
                "schema": strict_schema(response_model),
            },
        }
    request = urllib.request.Request(
        GROQ_CHAT_URL,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # Cloudflare may reject Python's default urllib identity.
            "User-Agent": GROQ_USER_AGENT,
        },
    )
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode())
            return dict(body["choices"][0]["message"])
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < MAX_RATE_LIMIT_RETRIES:
                time.sleep(_rate_limit_delay(error))
                continue
            raise GroqServiceError(_http_error_message(error.code)) from None
        except (urllib.error.URLError, TimeoutError):
            raise GroqServiceError(
                "Groq could not be reached. Check the network connection and try again."
            ) from None
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            raise GroqServiceError(
                "Groq returned an unexpected response. No PeopleOps Assurance Lab record was changed."
            ) from None

    raise GroqServiceError("Groq's usage limit was reached. Wait and try again.")
