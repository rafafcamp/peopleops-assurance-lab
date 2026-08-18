import json
from datetime import date

import pytest

from opsguard.agent_service import (
    AgentConclusion,
    AgentLimitError,
    AgentProviderResult,
    AgentServiceError,
    OfflineDemoAgentProvider,
    GroqAgentProvider,
    OpenAIAgentProvider,
    RecommendedAction,
    agent_tool_schemas,
    execute_read_only_tool,
    list_agent_tool_calls,
    review_agent_run,
    run_agent_investigation,
)
from opsguard.case_service import ValidationError, add_task, create_case
from opsguard.lifecycle_service import create_fictional_employee_onboarding


def counts(connection):
    return {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("cases", "tasks", "approvals", "exceptions", "case_notes")
    }


def test_read_only_case_tool_aggregates_attached_controls(populated_database):
    before = counts(populated_database)
    result = execute_read_only_tool(
        populated_database, "inspect_case_record", {"case_id": "CASE-0024"}
    )

    assert result["case"]["case_id"] == "CASE-0024"
    assert len(result["lifecycle_items"]) == 4
    assert counts(populated_database) == before


def test_unknown_tool_is_rejected(populated_database):
    with pytest.raises(AgentServiceError, match="not allowed"):
        execute_read_only_tool(populated_database, "delete_case", {"case_id": "CASE-0001"})


def test_optional_tool_dates_are_required_nullable_fields():
    schemas = {
        item["function"]["name"]: item["function"]["parameters"]
        for item in agent_tool_schemas()
    }

    assert schemas["check_deadlines"]["properties"]["as_of"]["type"] == [
        "string",
        "null",
    ]
    assert "as_of" in schemas["check_deadlines"]["required"]
    assert schemas["summarize_control_queue"]["properties"]["as_of"]["type"] == [
        "string",
        "null",
    ]
    assert "as_of" in schemas["summarize_control_queue"]["required"]
    assert "check_case_closure_readiness" in schemas


def test_offline_agent_builds_trace_but_does_not_change_operations(populated_database):
    before = counts(populated_database)
    run_id, conclusion = run_agent_investigation(
        populated_database,
        request_text="Investigate fictional CASE-0024 for deadlines and approvals.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )

    assert run_id.startswith("AGR-")
    assert conclusion.findings
    assert 1 <= len(list_agent_tool_calls(populated_database, run_id)) <= 10
    assert counts(populated_database) == before
    assert populated_database.execute(
        "SELECT status FROM agent_runs WHERE run_id = ?", (run_id,)
    ).fetchone()[0] == "COMPLETED"


def test_offline_agent_resolves_an_existing_person_name_to_their_case(populated_database):
    person_id, case_id = create_fictional_employee_onboarding(
        populated_database,
        full_name="Nina Calder",
        team="Operations",
        location="São Paulo",
        manager_id="MGR-001",
        owner_id="OPS-001",
        effective_date=date(2026, 8, 17),
        risk_level="LOW",
        actor_id="OPS-001",
    )

    run_id, conclusion = run_agent_investigation(
        populated_database,
        request_text="Investigate Nina Calder's onboarding controls.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )

    trace = list_agent_tool_calls(populated_database, run_id)
    assert trace[0]["tool_name"] == "lookup_fictional_person"
    assert json.loads(trace[0]["arguments_json"])["person_id"] == person_id
    assert any(case_id in item for item in conclusion.evidence_used)


def test_agent_recommends_and_human_approval_closes_an_eligible_case(
    populated_database,
):
    case_id = create_case(
        populated_database,
        case_type="GENERAL_OPERATIONS",
        title="Eligible agent closure case",
        subject_person_id="EMP-001",
        risk_level="LOW",
        owner_id="OPS-001",
        effective_date=date(2026, 8, 20),
        actor_id="OPS-001",
    )
    run_id, conclusion = run_agent_investigation(
        populated_database,
        request_text=f"Investigate whether fictional {case_id} is ready to close.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )

    assert conclusion.recommended_action.action_type == "CLOSE_CASE"
    assert conclusion.recommended_action.case_id == case_id
    assert populated_database.execute(
        "SELECT status FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == "OPEN"
    assert "check_case_closure_readiness" in {
        row["tool_name"] for row in list_agent_tool_calls(populated_database, run_id)
    }

    result = review_agent_run(
        populated_database,
        run_id=run_id,
        reviewer_id="OPS-002",
        decision="APPLIED",
        review_note="I verified every closure requirement and approve the status change.",
        approved_action=conclusion.recommended_action,
    )

    assert result == ("CASE_STATUS", case_id)
    assert populated_database.execute(
        "SELECT status FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == "CLOSED"
    actions = {
        row[0]
        for row in populated_database.execute(
            "SELECT action FROM audit_events WHERE case_id = ?", (case_id,)
        ).fetchall()
    }
    assert {"CASE_STATUS_CHANGED", "AGENT_RECOMMENDATION_APPLIED"} <= actions


def test_agent_refuses_to_recommend_closure_while_a_task_is_open(
    populated_database,
):
    case_id = create_case(
        populated_database,
        case_type="GENERAL_OPERATIONS",
        title="Blocked agent closure case",
        subject_person_id="EMP-001",
        risk_level="MEDIUM",
        owner_id="OPS-001",
        effective_date=date(2026, 8, 20),
        actor_id="OPS-001",
    )
    add_task(
        populated_database,
        case_id=case_id,
        title="Finish before closure",
        owner_id="OPS-001",
        due_date=date(2026, 8, 20),
        actor_id="OPS-001",
    )

    _, conclusion = run_agent_investigation(
        populated_database,
        request_text=f"Can fictional case {case_id} be closed?",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )

    assert conclusion.recommended_action.action_type == "NO_ACTION"
    assert any("Complete task" in item for item in conclusion.findings)


def test_hosted_style_closure_proposal_is_downgraded_by_local_blockers(
    populated_database,
):
    case_id = create_case(
        populated_database,
        case_type="GENERAL_OPERATIONS",
        title="Locally blocked hosted proposal",
        subject_person_id="EMP-001",
        risk_level="LOW",
        owner_id="OPS-001",
        effective_date=date(2026, 8, 20),
        actor_id="OPS-001",
    )
    add_task(
        populated_database,
        case_id=case_id,
        title="Local blocker",
        owner_id="OPS-001",
        due_date=date(2026, 8, 20),
        actor_id="OPS-001",
    )

    class UnsafeClosureProvider:
        provider_name = "TEST_HOSTED"
        model = "unsafe-closure-test"

        def investigate(self, *, request_text, tool_schemas, execute_tool):
            del request_text, tool_schemas, execute_tool
            return AgentProviderResult(
                conclusion=AgentConclusion(
                    executive_summary="The model proposed closure without checking.",
                    findings=["Unverified model finding."],
                    evidence_used=[],
                    missing_evidence=[],
                    risk_level="LOW",
                    recommended_action=RecommendedAction(
                        action_type="CLOSE_CASE",
                        case_id=case_id,
                        reason="Unverified model recommendation.",
                    ),
                    confidence_note="This proposal requires local validation.",
                )
            )

    run_id, conclusion = run_agent_investigation(
        populated_database,
        request_text=f"Close fictional case {case_id}.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=UnsafeClosureProvider(),
    )

    assert conclusion.recommended_action.action_type == "NO_ACTION"
    assert any("Complete task" in item for item in conclusion.findings)
    assert [
        row["tool_name"] for row in list_agent_tool_calls(populated_database, run_id)
    ] == ["check_case_closure_readiness"]


def test_human_rejection_changes_no_operational_record(populated_database):
    run_id, _ = run_agent_investigation(
        populated_database,
        request_text="Investigate fictional CASE-0024.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )
    before = counts(populated_database)

    result = review_agent_run(
        populated_database,
        run_id=run_id,
        reviewer_id="OPS-002",
        decision="REJECTED",
        review_note="I checked the trace and no operational write is needed.",
    )

    assert result == (None, None)
    assert counts(populated_database) == before
    assert populated_database.execute(
        "SELECT decision FROM agent_reviews WHERE run_id = ?", (run_id,)
    ).fetchone()[0] == "REJECTED"


def test_human_approval_applies_exactly_one_note_and_audits(populated_database):
    run_id, _ = run_agent_investigation(
        populated_database,
        request_text="Investigate fictional CASE-0024.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )
    before = counts(populated_database)
    action = RecommendedAction(
        action_type="ADD_NOTE",
        case_id="CASE-0024",
        note="Human-approved synthetic investigation note.",
        reason="Preserve verified evidence.",
    )

    entity_type, entity_id = review_agent_run(
        populated_database,
        run_id=run_id,
        reviewer_id="OPS-002",
        decision="APPLIED",
        review_note="I verified the case and approved this note only.",
        approved_action=action,
    )

    after = counts(populated_database)
    assert entity_type == "CASE_NOTE"
    assert entity_id.startswith("NOTE-")
    assert after["case_notes"] == before["case_notes"] + 1
    assert {name: value for name, value in after.items() if name != "case_notes"} == {
        name: value for name, value in before.items() if name != "case_notes"
    }
    actions = [row[0] for row in populated_database.execute(
        "SELECT action FROM audit_events WHERE entity_id IN (?, ?) ORDER BY audit_id",
        (entity_id, populated_database.execute("SELECT review_id FROM agent_reviews WHERE run_id = ?", (run_id,)).fetchone()[0]),
    )]
    assert actions == ["INVESTIGATION_NOTE_ADDED", "AGENT_RECOMMENDATION_APPLIED"]


def test_duplicate_human_review_is_blocked(populated_database):
    run_id, _ = run_agent_investigation(
        populated_database,
        request_text="Investigate fictional CASE-0001.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )
    review_agent_run(
        populated_database,
        run_id=run_id,
        reviewer_id="OPS-001",
        decision="REJECTED",
        review_note="Reviewed once.",
    )
    with pytest.raises(ValidationError, match="already been reviewed"):
        review_agent_run(
            populated_database,
            run_id=run_id,
            reviewer_id="OPS-001",
            decision="REJECTED",
            review_note="Attempted twice.",
        )


class RepeatingProvider:
    provider_name = "TEST"
    model = "repeat-test"

    def investigate(self, *, request_text, tool_schemas, execute_tool):
        del request_text, tool_schemas
        execute_tool("summarize_control_queue", {})
        execute_tool("summarize_control_queue", {})
        execute_tool("summarize_control_queue", {})
        raise AssertionError("The tool limit should stop this provider first")


def test_tool_limit_stops_run_and_records_safe_failure(populated_database):
    with pytest.raises(AgentLimitError, match="tool-call limit"):
        run_agent_investigation(
            populated_database,
            request_text="Review the fictional control queue.",
            requested_by="OPS-001",
            synthetic_confirmed=True,
            provider=RepeatingProvider(),
            max_tool_calls=2,
        )
    row = populated_database.execute(
        "SELECT status, error_message FROM agent_runs ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    assert row["status"] == "ERROR"
    assert "tool-call limit" in row["error_message"]


def test_repeated_tool_call_is_cached_and_visible(populated_database):
    class CachedProvider:
        provider_name = "TEST"
        model = "cache-test"

        def investigate(self, *, request_text, tool_schemas, execute_tool):
            del request_text, tool_schemas
            execute_tool("summarize_control_queue", {})
            execute_tool("summarize_control_queue", {})
            return AgentProviderResult(conclusion=AgentConclusion(
                executive_summary="Queue reviewed safely.",
                findings=["The duplicate call reused its first observation."],
                evidence_used=["Control queue"],
                missing_evidence=[],
                risk_level="LOW",
                recommended_action=RecommendedAction(action_type="NO_ACTION", reason="No write is required."),
                confidence_note="Deterministic test provider.",
            ))

    run_id, _ = run_agent_investigation(
        populated_database,
        request_text="Review the fictional queue.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=CachedProvider(),
    )
    trace = list_agent_tool_calls(populated_database, run_id)
    assert [row["status"] for row in trace] == ["COMPLETED", "CACHED"]
    assert json.loads(trace[0]["result_json"]) == json.loads(trace[1]["result_json"])


def test_real_looking_email_is_blocked_before_agent_run(populated_database):
    with pytest.raises(ValidationError, match="example.test"):
        run_agent_investigation(
            populated_database,
            request_text="Investigate employee@real-company.com",
            requested_by="OPS-001",
            synthetic_confirmed=True,
            provider=OfflineDemoAgentProvider(),
        )
    assert populated_database.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0] == 0


def test_groq_adapter_performs_tool_observation_loop_and_structured_finish():
    conclusion = AgentConclusion(
        executive_summary="The fictional case was checked.",
        findings=["No write is required."],
        evidence_used=["Case record"],
        missing_evidence=[],
        risk_level="LOW",
        recommended_action=RecommendedAction(
            action_type="NO_ACTION", reason="No exception was established."
        ),
        confidence_note="Based on the returned case evidence.",
    )

    class FakeGroq(GroqAgentProvider):
        def __init__(self):
            super().__init__(api_key="test-groq-key", model="fake-hosted")
            self.messages_seen = []

        def _chat(self, messages, tools=None, *, structured=False):
            self.messages_seen.append((list(messages), tools, structured))
            if len(self.messages_seen) == 1:
                return {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "call-1", "function": {"name": "inspect_case_record", "arguments": '{"case_id":"CASE-0001"}'}}
                ]}
            if not structured:
                return {"role": "assistant", "content": "Evidence collection is complete."}
            return {"role": "assistant", "content": conclusion.model_dump_json()}

    calls = []
    provider = FakeGroq()
    result = provider.investigate(
        request_text="Inspect fictional CASE-0001",
        tool_schemas=[],
        execute_tool=lambda name, arguments: calls.append((name, arguments)) or {"case": {"case_id": "CASE-0001"}},
    )

    assert result.conclusion == conclusion
    assert calls == [("inspect_case_record", {"case_id": "CASE-0001"})]
    assert "tool named json" in provider.messages_seen[0][0][0]["content"]
    assert "Conclusion JSON schema:" not in provider.messages_seen[0][0][0]["content"]
    assert provider.messages_seen[1][0][-1]["role"] == "tool"
    assert provider.messages_seen[1][0][-1]["tool_call_id"] == "call-1"
    assert provider.messages_seen[2][2] is True


def test_groq_agent_requires_a_key():
    with pytest.raises(AgentServiceError, match="Groq API key"):
        GroqAgentProvider(api_key=" ")


def test_openai_adapter_performs_function_call_loop_without_remote_storage():
    conclusion = AgentConclusion(
        executive_summary="The fictional queue was checked.",
        findings=["Evidence was read."],
        evidence_used=["Control queue"],
        missing_evidence=[],
        risk_level="LOW",
        recommended_action=RecommendedAction(
            action_type="NO_ACTION", reason="No write is required."
        ),
        confidence_note="Based on the returned queue.",
    )

    class Item:
        type = "function_call"
        name = "summarize_control_queue"
        arguments = "{}"
        call_id = "call-1"

    class Response:
        def __init__(self, output, output_text="", response_id="response-1"):
            self.output = output
            self.output_text = output_text
            self.id = response_id

    class Responses:
        def __init__(self):
            self.calls = []

        def create(self, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                return Response([Item()])
            return Response([], conclusion.model_dump_json(), "response-2")

    class Client:
        def __init__(self):
            self.responses = Responses()

    provider = OpenAIAgentProvider.__new__(OpenAIAgentProvider)
    provider.model = "fake-hosted"
    provider._client = Client()
    tool_calls = []
    result = provider.investigate(
        request_text="Review the fictional queue",
        tool_schemas=[{
            "type": "function",
            "function": {
                "name": "summarize_control_queue",
                "description": "Summarize queue",
                "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            },
        }],
        execute_tool=lambda name, arguments: tool_calls.append((name, arguments)) or {"counts": {}},
    )

    assert result.conclusion == conclusion
    assert result.response_id == "response-2"
    assert tool_calls == [("summarize_control_queue", {})]
    assert all(call["store"] is False for call in provider._client.responses.calls)
    assert provider._client.responses.calls[0]["tools"][0]["strict"] is True
    assert provider._client.responses.calls[1]["input"][-1]["type"] == "function_call_output"
