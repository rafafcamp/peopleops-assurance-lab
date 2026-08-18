from datetime import date

import pytest

from opsguard.audit_service import list_audit_events
from opsguard.case_service import ValidationError
from opsguard.case_service import change_case_status
from opsguard.lifecycle_service import (
    build_lifecycle_queue,
    create_fictional_employee_onboarding,
    create_lifecycle_case,
    evaluate_lifecycle_controls,
    lifecycle_summary,
    list_lifecycle_items,
    record_item_approval,
    seed_lifecycle_items,
    update_item_status,
)


def test_new_fictional_employee_creates_full_onboarding_workflow(populated_database):
    person_id, case_id = create_fictional_employee_onboarding(
        populated_database,
        full_name="Jane Smith",
        team="Operations",
        location="London",
        manager_id="MGR-001",
        owner_id="OPS-001",
        effective_date="2026-08-24",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )

    person = populated_database.execute(
        """SELECT employee_code, full_name, email, role, manager_id, is_fictional,
                  team, location FROM people WHERE person_id = ?""",
        (person_id,),
    ).fetchone()
    assert person_id == "EMP-041"
    assert tuple(person) == (
        "E0041",
        "Jane Smith",
        "employee041@example.test",
        "EMPLOYEE",
        "MGR-001",
        1,
        "Operations",
        "London",
    )
    event = populated_database.execute(
        "SELECT event_type FROM lifecycle_events WHERE case_id = ?", (case_id,)
    ).fetchone()
    assert event["event_type"] == "ONBOARDING"
    assert populated_database.execute(
        "SELECT COUNT(*) FROM lifecycle_items WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == 4
    actions = [
        row["action"]
        for row in populated_database.execute(
            "SELECT action FROM audit_events WHERE entity_id IN (?, ?)",
            (person_id, case_id),
        )
    ]
    assert "FICTIONAL_EMPLOYEE_CREATED" in actions
    assert "CASE_CREATED" in actions


def test_duplicate_fictional_employee_name_is_blocked(populated_database):
    before_people = populated_database.execute("SELECT COUNT(*) FROM people").fetchone()[0]
    with pytest.raises(ValidationError, match="already exists"):
        create_fictional_employee_onboarding(
            populated_database,
            full_name="Avery Brooks",
            team="Operations",
            location="London",
            manager_id="MGR-001",
            owner_id="OPS-001",
            effective_date="2026-08-24",
            risk_level="MEDIUM",
            actor_id="OPS-001",
        )
    assert populated_database.execute("SELECT COUNT(*) FROM people").fetchone()[0] == before_people


def test_new_employee_and_case_roll_back_together(populated_database, monkeypatch):
    def fail_workflow(*args, **kwargs):
        raise RuntimeError("simulated workflow failure")

    monkeypatch.setattr("opsguard.lifecycle_service.create_lifecycle_case", fail_workflow)
    with pytest.raises(RuntimeError, match="simulated workflow failure"):
        create_fictional_employee_onboarding(
            populated_database,
            full_name="Jane Smith",
            team="Operations",
            location="London",
            manager_id="MGR-001",
            owner_id="OPS-001",
            effective_date="2026-08-24",
            risk_level="MEDIUM",
            actor_id="OPS-001",
        )
    assert populated_database.execute(
        "SELECT COUNT(*) FROM people WHERE full_name = 'Jane Smith'"
    ).fetchone()[0] == 0
    assert populated_database.execute(
        "SELECT COUNT(*) FROM audit_events WHERE action = 'FICTIONAL_EMPLOYEE_CREATED'"
    ).fetchone()[0] == 0


def test_lifecycle_queue_summarizes_attention_without_changing_records(
    populated_database,
):
    before = populated_database.total_changes
    queue = build_lifecycle_queue(populated_database, as_of=date(2026, 8, 21))

    assert len(queue) == 40
    assert {row["event_type"] for row in queue} == {"ONBOARDING", "OFFBOARDING"}
    assert all("overdue_items" in row for row in queue)
    assert all("pending_approvals" in row for row in queue)
    assert all("access_remaining" in row for row in queue)
    assert all("outstanding_equipment" in row for row in queue)
    assert all("avoidable_cost" in row for row in queue)
    assert populated_database.total_changes == before


def test_lifecycle_seed_is_repeatable(populated_database):
    assert seed_lifecycle_items(populated_database) == 0
    count = populated_database.execute("SELECT COUNT(*) FROM lifecycle_items").fetchone()[0]
    assert count == 160


def test_new_onboarding_case_has_four_control_items(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    items = list_lifecycle_items(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    assert len(items) == 4
    assert sum(item["requires_approval"] for item in items) == 3
    assert all(item["sla_state"] == "ON_TRACK" for item in items)


def test_only_assigned_manager_can_approve_lifecycle_item(populated_database):
    item_id = "ITEM-0001-APPLICATION_ACCESS"
    with pytest.raises(ValidationError, match="assigned manager"):
        record_item_approval(
            populated_database,
            item_id=item_id,
            decision="APPROVED",
            actor_id="MGR-002",
        )


def test_completion_requires_manager_approval(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    item_id = f"ITEM-{case_id.removeprefix('CASE-')}-APPLICATION_ACCESS"
    with pytest.raises(ValidationError, match="approval"):
        update_item_status(
            populated_database,
            item_id=item_id,
            new_status="COMPLETE",
            completed_on="2026-08-19",
            actor_id="OPS-001",
        )
    record_item_approval(
        populated_database, item_id=item_id, decision="APPROVED", actor_id="MGR-001"
    )
    update_item_status(
        populated_database,
        item_id=item_id,
        new_status="COMPLETE",
        completed_on="2026-08-19",
        actor_id="OPS-001",
    )
    item = populated_database.execute(
        "SELECT status FROM lifecycle_items WHERE item_id = ?", (item_id,)
    ).fetchone()
    assert item["status"] == "COMPLETE"


def test_updating_one_lifecycle_item_does_not_change_its_siblings(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="OFFBOARDING",
        subject_person_id="EMP-002",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    target_id = f"ITEM-{case_id.removeprefix('CASE-')}-HARDWARE"
    before = {
        row["item_id"]: row["status"]
        for row in populated_database.execute(
            "SELECT item_id, status FROM lifecycle_items WHERE case_id = ?", (case_id,)
        )
    }

    update_item_status(
        populated_database,
        item_id=target_id,
        new_status="COMPLETE",
        completed_on="2026-08-19",
        actor_id="OPS-001",
    )

    after = {
        row["item_id"]: row["status"]
        for row in populated_database.execute(
            "SELECT item_id, status FROM lifecycle_items WHERE case_id = ?", (case_id,)
        )
    }
    assert after[target_id] == "COMPLETE"
    assert all(
        after[item_id] == status
        for item_id, status in before.items()
        if item_id != target_id
    )


def test_overdue_offboarding_access_creates_critical_escalation(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="OFFBOARDING",
        subject_person_id="EMP-002",
        owner_id="OPS-001",
        effective_date="2026-08-01",
        risk_level="HIGH",
        actor_id="OPS-001",
    )
    result = evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    exceptions = populated_database.execute(
        "SELECT * FROM exceptions WHERE case_id = ? ORDER BY exception_id", (case_id,)
    ).fetchall()
    access_exceptions = [
        item for item in exceptions if item["source_rule"] == "OFFBOARDING_ACCESS_OVERDUE"
    ]
    assert result["created"] == 4
    assert len(access_exceptions) == 3
    assert all(item["severity"] == "CRITICAL" for item in access_exceptions)
    assert all(item["escalation_level"] == 3 for item in access_exceptions)


def test_control_evaluation_does_not_duplicate_exceptions(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="OFFBOARDING",
        subject_person_id="EMP-002",
        owner_id="OPS-001",
        effective_date="2026-08-01",
        risk_level="HIGH",
        actor_id="OPS-001",
    )
    evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    count = populated_database.execute(
        "SELECT COUNT(*) FROM exceptions WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    assert count == 4


def test_completion_auto_resolves_control_exception(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="OFFBOARDING",
        subject_person_id="EMP-002",
        owner_id="OPS-001",
        effective_date="2026-08-01",
        risk_level="HIGH",
        actor_id="OPS-001",
    )
    evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    item_id = f"ITEM-{case_id.removeprefix('CASE-')}-MARKET_DATA"
    update_item_status(
        populated_database,
        item_id=item_id,
        new_status="COMPLETE",
        completed_on="2026-08-11",
        actor_id="OPS-001",
    )
    result = evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    exception = populated_database.execute(
        "SELECT status FROM exceptions WHERE case_id = ? AND source_entity_id = ?",
        (case_id, item_id),
    ).fetchone()
    assert result["resolved"] == 1
    assert exception["status"] == "RESOLVED"


def test_offboarding_cost_exposure_is_calculated(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="OFFBOARDING",
        subject_person_id="EMP-002",
        owner_id="OPS-001",
        effective_date="2026-08-01",
        risk_level="HIGH",
        actor_id="OPS-001",
    )
    summary = lifecycle_summary(
        populated_database, case_id=case_id, as_of=date(2026, 8, 11)
    )
    assert summary["overdue_items"] == 4
    assert summary["monthly_cost"] == 225.0
    assert summary["avoidable_cost"] == 75.0


def test_lifecycle_actions_are_audited(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    actions = [event["action"] for event in list_audit_events(populated_database, case_id=case_id)]
    assert "CASE_CREATED" in actions
    assert "LIFECYCLE_WORKFLOW_CREATED" in actions


def test_required_lifecycle_item_cannot_be_not_required(populated_database):
    with pytest.raises(ValidationError, match="required lifecycle item"):
        update_item_status(
            populated_database,
            item_id="ITEM-0001-HARDWARE",
            new_status="NOT_REQUIRED",
            completed_on=None,
            actor_id="OPS-001",
        )


def test_incomplete_lifecycle_case_cannot_close(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    with pytest.raises(ValidationError, match="lifecycle items"):
        change_case_status(
            populated_database,
            case_id=case_id,
            new_status="CLOSED",
            actor_id="OPS-001",
        )


def test_healthy_onboarding_can_complete_and_close(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    items = list_lifecycle_items(
        populated_database, case_id=case_id, as_of=date(2026, 8, 19)
    )
    for item in items:
        if item["requires_approval"]:
            record_item_approval(
                populated_database,
                item_id=item["item_id"],
                decision="APPROVED",
                actor_id="MGR-001",
            )
        update_item_status(
            populated_database,
            item_id=item["item_id"],
            new_status="COMPLETE",
            completed_on="2026-08-19",
            actor_id="OPS-001",
        )
    result = evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 20)
    )
    change_case_status(
        populated_database,
        case_id=case_id,
        new_status="CLOSED",
        actor_id="OPS-001",
    )
    assert result["created"] == 0
    assert populated_database.execute(
        "SELECT status FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == "CLOSED"


def test_late_onboarding_creates_high_sla_exceptions(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-01",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 3)
    )
    exceptions = populated_database.execute(
        "SELECT severity, escalation_level FROM exceptions WHERE case_id = ?",
        (case_id,),
    ).fetchall()
    assert len(exceptions) == 4
    assert all(item["severity"] == "HIGH" for item in exceptions)
    assert all(item["escalation_level"] == 1 for item in exceptions)


def test_imported_provisioning_without_approval_is_detected(populated_database):
    case_id = create_lifecycle_case(
        populated_database,
        event_type="ONBOARDING",
        subject_person_id="EMP-001",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        risk_level="MEDIUM",
        actor_id="OPS-001",
    )
    item_id = f"ITEM-{case_id.removeprefix('CASE-')}-APPLICATION_ACCESS"
    # Simulate a bad imported record that bypassed the service validation.
    populated_database.execute(
        "UPDATE lifecycle_items SET status = 'COMPLETE' WHERE item_id = ?", (item_id,)
    )
    populated_database.commit()
    evaluate_lifecycle_controls(
        populated_database, case_id=case_id, as_of=date(2026, 8, 19)
    )
    finding = populated_database.execute(
        "SELECT source_rule, severity FROM exceptions WHERE source_entity_id = ?", (item_id,)
    ).fetchone()
    assert finding["source_rule"] == "PROVISIONED_WITHOUT_APPROVAL"
    assert finding["severity"] == "HIGH"
