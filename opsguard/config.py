"""Safe local configuration helpers independent of Streamlit."""

from __future__ import annotations

import os
from collections.abc import Mapping

from opsguard.ai_service import DEFAULT_AI_MODEL
from opsguard.agent_service import DEFAULT_OPENAI_AGENT_MODEL
from opsguard.groq_service import DEFAULT_GROQ_MODEL


def _usable_api_key(value: str) -> str:
    """Treat documentation placeholders as missing credentials."""
    cleaned = value.strip()
    normalized = cleaned.lower()
    placeholders = (
        "replace-with",
        "your-api-key",
        "your_api_key",
        "insert-key",
        "example-key",
    )
    if not cleaned or any(marker in normalized for marker in placeholders):
        return ""
    return cleaned


def get_ai_configuration(
    secrets: Mapping[str, object] | None = None,
    environ: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Return the API key and model without logging or persisting either value."""
    safe_secrets = secrets or {}
    safe_environ = environ if environ is not None else os.environ
    api_key = _usable_api_key(str(safe_secrets.get("OPENAI_API_KEY", "") or ""))
    model = str(safe_secrets.get("OPSGUARD_AI_MODEL", "") or "")
    return (
        api_key or _usable_api_key(safe_environ.get("OPENAI_API_KEY", "")),
        model or safe_environ.get("OPSGUARD_AI_MODEL", DEFAULT_AI_MODEL),
    )


def get_agent_configuration(
    secrets: Mapping[str, object] | None = None,
    environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return provider settings without exposing or persisting credentials."""
    safe_secrets = secrets or {}
    safe_environ = environ if environ is not None else os.environ

    def setting(name: str, default: str) -> str:
        return str(safe_secrets.get(name, "") or safe_environ.get(name, "") or default).strip()

    openai_key = _usable_api_key(str(safe_secrets.get("OPENAI_API_KEY", "") or ""))
    groq_key = _usable_api_key(str(safe_secrets.get("GROQ_API_KEY", "") or ""))
    return {
        "groq_model": setting("OPSGUARD_GROQ_MODEL", DEFAULT_GROQ_MODEL),
        "groq_api_key": groq_key
        or _usable_api_key(safe_environ.get("GROQ_API_KEY", "")),
        "openai_model": setting("OPSGUARD_AGENT_OPENAI_MODEL", DEFAULT_OPENAI_AGENT_MODEL),
        "openai_api_key": openai_key
        or _usable_api_key(safe_environ.get("OPENAI_API_KEY", "")),
    }
