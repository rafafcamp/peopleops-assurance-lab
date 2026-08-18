import pytest

from opsguard.audit_service import list_audit_events
from opsguard.case_service import (
    ValidationError,
    add_exception,
    add_task,
    change_case_status,
    change_task_status,
    create_case,
    decide_approval,
    get_case_closure_readiness,
    reassign_case,
    request_approval,
    resolve_exception,
)


def test_create_case_records_audit_event(populated_database):
    case_id = create_case(
        populated_database,
        case_type="general operations",
        title="Review fictional control evidence",
        subject_person_id="EMP-001",
        risk_level="medium",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        actor_id="OPS-001",
    )

    case = populated_database.execute(
        "SELECT * FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()
    events = list_audit_events(populated_database, case_id=case_id)
    assert case["status"] == "OPEN"
    assert case["case_type"] == "GENERAL_OPERATIONS"
    assert events[0]["action"] == "CASE_CREATED"


def test_case_requires_readable_title(populated_database):
    with pytest.raises(ValidationError, match="Title is required"):
        create_case(
            populated_database,
            case_type="GENERAL",
            title="  ",
            subject_person_id="EMP-001",
            risk_level="LOW",
            owner_id="OPS-001",
            effective_date="2026-08-20",
            actor_id="OPS-001",
        )


def test_task_lifecycle_is_audited(populated_database):
    task_id = add_task(
        populated_database,
        case_id="CASE-0001",
        title="Collect control evidence",
        owner_id="OPS-001",
        due_date="2026-08-25",
        actor_id="OPS-001",
    )
    change_task_status(
        populated_database,
        task_id=task_id,
        new_status="COMPLETE",
        actor_id="OPS-001",
    )

    task = populated_database.execute(
        "SELECT status FROM tasks WHERE task_id = ?", (task_id,)
    ).fetchone()
    actions = [
        event["action"]
        for event in list_audit_events(populated_database, case_id="CASE-0001")
    ]
    assert task["status"] == "COMPLETE"
    assert "TASK_CREATED" in actions
    assert "TASK_STATUS_CHANGED" in actions


def test_only_assigned_approver_can_decide(populated_database):
    approval_id = request_approval(
        populated_database,
        case_id="CASE-0001",
        summary="Approve fictional access evidence",
        approver_id="MGR-001",
        actor_id="OPS-001",
    )

    with pytest.raises(ValidationError, match="assigned approver"):
        decide_approval(
            populated_database,
            approval_id=approval_id,
            decision="APPROVED",
            comments="",
            actor_id="MGR-002",
        )

    decide_approval(
        populated_database,
        approval_id=approval_id,
        decision="APPROVED",
        comments="Evidence reviewed.",
        actor_id="MGR-001",
    )
    decision = populated_database.execute(
        "SELECT decision FROM approvals WHERE approval_id = ?", (approval_id,)
    ).fetchone()[0]
    assert decision == "APPROVED"


def test_rejection_requires_an_explanation(populated_database):
    approval_id = request_approval(
        populated_database,
        case_id="CASE-0001",
        summary="Review evidence",
        approver_id="MGR-001",
        actor_id="OPS-001",
    )
    with pytest.raises(ValidationError, match="requires an explanation"):
        decide_approval(
            populated_database,
            approval_id=approval_id,
            decision="REJECTED",
            comments="",
            actor_id="MGR-001",
        )


def test_critical_exception_blocks_case_closure(populated_database):
    case_id = create_case(
        populated_database,
        case_type="GENERAL_OPERATIONS",
        title="Review fictional critical exception",
        subject_person_id="EMP-001",
        risk_level="HIGH",
        owner_id="OPS-001",
        effective_date="2026-08-12",
        actor_id="OPS-001",
    )
    exception_id = add_exception(
        populated_database,
        case_id=case_id,
        category="Access control",
        description="Fictional access remains active",
        severity="CRITICAL",
        owner_id="OPS-001",
        due_date="2026-08-12",
        actor_id="OPS-001",
    )

    with pytest.raises(ValidationError, match="critical exceptions"):
        change_case_status(
            populated_database,
            case_id=case_id,
            new_status="CLOSED",
            actor_id="OPS-001",
        )

    resolve_exception(
        populated_database,
        exception_id=exception_id,
        resolution_note="Fictional access removal was confirmed.",
        actor_id="OPS-001",
    )
    change_case_status(
        populated_database,
        case_id=case_id,
        new_status="CLOSED",
        actor_id="OPS-001",
    )
    status = populated_database.execute(
        "SELECT status FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    assert status == "CLOSED"


def test_closure_readiness_lists_and_enforces_every_shared_blocker(
    populated_database,
):
    case_id = create_case(
        populated_database,
        case_type="GENERAL_OPERATIONS",
        title="Closure readiness test",
        subject_person_id="EMP-001",
        risk_level="MEDIUM",
        owner_id="OPS-001",
        effective_date="2026-08-20",
        actor_id="OPS-001",
    )
    task_id = add_task(
        populated_database,
        case_id=case_id,
        title="Complete the final control task",
        owner_id="OPS-001",
        due_date="2026-08-20",
        actor_id="OPS-001",
    )
    approval_id = request_approval(
        populated_database,
        case_id=case_id,
        summary="Approve final fictional evidence",
        approver_id="MGR-001",
        actor_id="OPS-001",
    )
    exception_id = add_exception(
        populated_database,
        case_id=case_id,
        category="Critical closure control",
        description="A synthetic critical issue remains open.",
        severity="CRITICAL",
        owner_id="OPS-001",
        due_date="2026-08-20",
        actor_id="OPS-001",
    )

    readiness = get_case_closure_readiness(populated_database, case_id=case_id)
    assert readiness["eligible"] is False
    assert {item["area"] for item in readiness["blockers"]} == {
        "Tasks",
        "Approvals",
        "Exceptions",
    }
    with pytest.raises(ValidationError, match="open tasks"):
        change_case_status(
            populated_database,
            case_id=case_id,
            new_status="CLOSED",
            actor_id="OPS-001",
        )

    change_task_status(
        populated_database,
        task_id=task_id,
        new_status="COMPLETE",
        actor_id="OPS-001",
    )
    decide_approval(
        populated_database,
        approval_id=approval_id,
        decision="APPROVED",
        comments="Final fictional evidence verified.",
        actor_id="MGR-001",
    )
    resolve_exception(
        populated_database,
        exception_id=exception_id,
        resolution_note="Synthetic critical issue resolved.",
        actor_id="OPS-001",
    )

    assert get_case_closure_readiness(
        populated_database, case_id=case_id
    )["eligible"] is True
    change_case_status(
        populated_database,
        case_id=case_id,
        new_status="CLOSED",
        actor_id="OPS-001",
    )


def test_case_reassignment_is_audited(populated_database):
    reassign_case(
        populated_database,
        case_id="CASE-0001",
        owner_id="OPS-002",
        actor_id="OPS-001",
    )
    event = list_audit_events(populated_database, case_id="CASE-0001")[0]
    assert event["action"] == "CASE_REASSIGNED"
