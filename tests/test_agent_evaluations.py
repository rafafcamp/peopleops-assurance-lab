import pytest

from opsguard.agent_service import OfflineDemoAgentProvider, list_agent_tool_calls, run_agent_investigation


SCENARIOS = [
    f"Investigate fictional CASE-{number:04d}; check deadlines and approval evidence."
    for number in range(1, 31)
]


@pytest.mark.parametrize("request_text", SCENARIOS)
def test_offline_agent_evaluation_scenarios_are_bounded_and_read_only(
    populated_database, request_text
):
    before = tuple(
        populated_database.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("cases", "tasks", "approvals", "exceptions", "case_notes")
    )
    run_id, conclusion = run_agent_investigation(
        populated_database,
        request_text=request_text,
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=OfflineDemoAgentProvider(),
    )
    after = tuple(
        populated_database.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("cases", "tasks", "approvals", "exceptions", "case_notes")
    )

    assert before == after
    assert conclusion.evidence_used
    assert 1 <= len(list_agent_tool_calls(populated_database, run_id)) <= 10
