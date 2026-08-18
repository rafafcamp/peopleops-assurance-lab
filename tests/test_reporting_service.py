from datetime import date

import pytest

from opsguard.case_service import add_task, change_case_status, change_task_status, create_case
from opsguard.reporting_service import ReportFilters, build_management_report


def test_sla_formula_matches_eligible_lifecycle_evidence(populated_database):
    report = build_management_report(populated_database, as_of="2026-08-12")
    evidence = [row for row in report["control_evidence"] if "item_id" in row]
    eligible = [
        row
        for row in evidence
        if row["is_required"]
        and row["status"] != "NOT_REQUIRED"
        and row["due_date"] <= "2026-08-12"
    ]
    on_time = [
        row
        for row in eligible
        if row["completed_at"] and row["completed_at"][:10] <= row["due_date"]
    ]

    assert report["metrics"]["sla_eligible"] == len(eligible)
    assert report["metrics"]["sla_on_time"] == len(on_time)
    assert report["metrics"]["sla_compliance"] == pytest.approx(
        len(on_time) / len(eligible)
    )


def test_filters_apply_to_dashboard_and_drilldowns(populated_database):
    report = build_management_report(
        populated_database,
        filters=ReportFilters(workflows=("OFFBOARDING",), statuses=("OPEN",)),
        as_of=date(2026, 8, 12),
    )

    assert report["case_details"]
    assert all(row["workflow"] == "OFFBOARDING" for row in report["case_details"])
    assert all(row["status"] == "OPEN" for row in report["case_details"])
    assert report["metrics"]["open_cases"] == len(report["case_details"])
    assert report["drilldowns"]["All filtered cases"] == {
        row["case_id"] for row in report["case_details"]
    }


def test_overdue_task_creates_case_level_drilldown(populated_database):
    case_id = "CASE-0003"
    task_id = add_task(
        populated_database,
        case_id=case_id,
        title="Collect fictional evidence",
        owner_id="OPS-001",
        due_date="2026-08-01",
        actor_id="OPS-001",
    )
    report = build_management_report(populated_database, as_of="2026-08-12")

    assert any(row["record_id"] == task_id for row in report["overdue_tasks"])
    assert case_id in report["drilldowns"]["Open and overdue cases"]


def test_completion_timestamps_and_average_are_recorded(populated_database):
    case_id = create_case(
        populated_database,
        case_type="GENERAL_OPERATIONS",
        title="Fictional completion timing case",
        subject_person_id="EMP-001",
        risk_level="LOW",
        owner_id="OPS-001",
        effective_date="2026-08-12",
        actor_id="OPS-001",
    )
    task_id = add_task(
        populated_database,
        case_id=case_id,
        title="Close this fictional task",
        owner_id="OPS-001",
        due_date="2026-08-12",
        actor_id="OPS-001",
    )
    change_task_status(
        populated_database, task_id=task_id, new_status="COMPLETE", actor_id="OPS-001"
    )
    change_case_status(
        populated_database, case_id=case_id, new_status="CLOSED", actor_id="OPS-001"
    )
    completed_at = populated_database.execute(
        "SELECT completed_at FROM tasks WHERE task_id = ?", (task_id,)
    ).fetchone()[0]
    closed_at = populated_database.execute(
        "SELECT closed_at FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()[0]

    assert completed_at
    assert closed_at
    report = build_management_report(populated_database, as_of="2026-08-12")
    assert report["metrics"]["completion_coverage"] == 1
    assert report["metrics"]["average_completion_days"] is not None


def test_fictional_avoidable_cost_formula(populated_database):
    populated_database.execute(
        """UPDATE lifecycle_items
           SET status = 'PENDING', monthly_cost = 300, due_date = '2026-08-02'
           WHERE item_id = 'ITEM-0021-APPLICATION_ACCESS'"""
    )
    populated_database.execute(
        "UPDATE cases SET effective_date = '2026-08-02' WHERE case_id = 'CASE-0021'"
    )
    report = build_management_report(
        populated_database,
        filters=ReportFilters(workflows=("OFFBOARDING",)),
        as_of="2026-08-12",
    )

    assert report["metrics"]["fictional_avoidable_cost"] >= 100.0
