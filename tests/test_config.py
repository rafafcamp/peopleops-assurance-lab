from opsguard.ai_service import DEFAULT_AI_MODEL
from opsguard.agent_service import DEFAULT_OPENAI_AGENT_MODEL
from opsguard.config import get_agent_configuration, get_ai_configuration
from opsguard.groq_service import DEFAULT_GROQ_MODEL


def test_ai_configuration_works_without_secrets_or_environment():
    assert get_ai_configuration({}, {}) == ("", DEFAULT_AI_MODEL)


def test_local_secrets_take_precedence_without_exposing_values():
    assert get_ai_configuration(
        {"OPENAI_API_KEY": "secret-key", "OPSGUARD_AI_MODEL": "model-from-secrets"},
        {"OPENAI_API_KEY": "environment-key", "OPSGUARD_AI_MODEL": "environment-model"},
    ) == ("secret-key", "model-from-secrets")


def test_environment_is_a_supported_fallback():
    assert get_ai_configuration(
        {}, {"OPENAI_API_KEY": "environment-key", "OPSGUARD_AI_MODEL": "environment-model"}
    ) == ("environment-key", "environment-model")


def test_example_placeholder_is_not_treated_as_a_configured_key():
    assert get_ai_configuration(
        {"OPENAI_API_KEY": "replace-with-your-local-api-key"}, {}
    ) == ("", DEFAULT_AI_MODEL)
    assert get_agent_configuration(
        {"GROQ_API_KEY": "replace-with-your-groq-api-key"}, {}
    )["groq_api_key"] == ""


def test_agent_configuration_has_free_hosted_defaults():
    assert get_agent_configuration({}, {}) == {
        "groq_model": DEFAULT_GROQ_MODEL,
        "groq_api_key": "",
        "openai_model": DEFAULT_OPENAI_AGENT_MODEL,
        "openai_api_key": "",
    }


def test_agent_configuration_can_be_overridden_without_exposing_key():
    assert get_agent_configuration(
        {
            "GROQ_API_KEY": "free-hosted-key",
            "OPSGUARD_GROQ_MODEL": "hosted-free-model",
            "OPSGUARD_AGENT_OPENAI_MODEL": "hosted-model",
            "OPENAI_API_KEY": "secret-key",
        },
        {},
    ) == {
        "groq_model": "hosted-free-model",
        "groq_api_key": "free-hosted-key",
        "openai_model": "hosted-model",
        "openai_api_key": "secret-key",
    }
