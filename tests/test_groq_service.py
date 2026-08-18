import json
import io
import urllib.error

import pytest

from opsguard.agent_service import AgentConclusion
from opsguard.ai_service import CaseProposal
from opsguard.groq_service import GroqServiceError, groq_chat_completion, strict_schema


def test_groq_case_proposal_schema_requires_every_nullable_field():
    schema = strict_schema(CaseProposal)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])
    assert "lifecycle_event_type" in schema["required"]
    assert "subject_person_id" in schema["required"]


def test_groq_agent_schema_applies_strict_rules_to_nested_action():
    schema = strict_schema(AgentConclusion)
    action = schema["$defs"]["RecommendedAction"]
    assert action["additionalProperties"] is False
    assert set(action["required"]) == set(action["properties"])


def test_groq_request_uses_bearer_key_and_strict_response_schema(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": "{}"}}]}
            ).encode()

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr("opsguard.groq_service.urllib.request.urlopen", fake_urlopen)
    message = groq_chat_completion(
        api_key="test-secret-key",
        model="test-model",
        messages=[{"role": "user", "content": "synthetic request"}],
        response_model=CaseProposal,
        timeout=12,
    )

    payload = json.loads(captured["request"].data)
    assert captured["request"].get_header("Authorization") == "Bearer test-secret-key"
    assert captured["request"].get_header("User-agent") == "PeopleOps-Assurance-Lab/1.0"
    assert captured["timeout"] == 12
    assert payload["model"] == "test-model"
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert message["content"] == "{}"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, "rejected the API key"),
        (403, "blocked the request"),
        (429, "usage limit was reached"),
        (500, "temporarily unavailable"),
    ],
)
def test_groq_http_errors_are_safe_and_specific(monkeypatch, status, expected):
    monkeypatch.setattr("opsguard.groq_service.time.sleep", lambda seconds: None)

    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url,
            status,
            "provider detail must remain private",
            {},
            None,
        )

    monkeypatch.setattr("opsguard.groq_service.urllib.request.urlopen", fake_urlopen)

    with pytest.raises(GroqServiceError, match=expected) as raised:
        groq_chat_completion(
            api_key="test-secret-key",
            model="test-model",
            messages=[{"role": "user", "content": "synthetic request"}],
        )

    assert "test-secret-key" not in str(raised.value)
    assert "provider detail" not in str(raised.value)


def test_groq_retries_once_after_provider_token_window_resets(monkeypatch):
    attempts = []
    waits = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": "OK"}}]}
            ).encode()

    def fake_urlopen(request, timeout):
        attempts.append((request, timeout))
        if len(attempts) == 1:
            raise urllib.error.HTTPError(
                request.full_url,
                429,
                "rate limited",
                {"x-ratelimit-reset-tokens": "1.5s"},
                None,
            )
        return Response()

    monkeypatch.setattr("opsguard.groq_service.urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("opsguard.groq_service.time.sleep", waits.append)

    message = groq_chat_completion(
        api_key="test-secret-key",
        model="test-model",
        messages=[{"role": "user", "content": "synthetic request"}],
    )

    assert message["content"] == "OK"
    assert len(attempts) == 2
    assert waits == [2.0]


def test_groq_prefers_exact_retry_duration_from_safe_error_message(monkeypatch):
    attempts = []
    waits = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": "OK"}}]}
            ).encode()

    def fake_urlopen(request, timeout):
        attempts.append((request, timeout))
        if len(attempts) == 1:
            body = io.BytesIO(
                json.dumps(
                    {"error": {"message": "Please try again in 3.25s."}}
                ).encode()
            )
            raise urllib.error.HTTPError(
                request.full_url,
                429,
                "rate limited",
                {"x-ratelimit-reset-tokens": "50s"},
                body,
            )
        return Response()

    monkeypatch.setattr("opsguard.groq_service.urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("opsguard.groq_service.time.sleep", waits.append)

    groq_chat_completion(
        api_key="test-secret-key",
        model="test-model",
        messages=[{"role": "user", "content": "synthetic request"}],
    )

    assert waits == [3.75]
