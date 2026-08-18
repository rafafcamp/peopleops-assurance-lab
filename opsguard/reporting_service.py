"""Management reporting calculations kept separate from the Streamlit interface."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable

from opsguard.workflow_labels import case_workflow_label


@dataclass(frozen=True)
class ReportFilters:
    """Optional filters shared by the dashboard and its Excel export."""

    workflows: tuple[str, ...] = ()
    teams: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    owners: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    date_from: str | None = None
    date_to: str | None = None


METRIC_DEFINITIONS = [
    {
        "metric": "Onboarding cases",
        "definition": "Filtered employee-lifecycle cases whose workflow is Onboarding.",
        "formula": "Count of distinct filtered cases where workflow = ONBOARDING.",
    },
    {
        "metric": "Offboarding cases",
        "definition": "Filtered employee-lifecycle cases whose workflow is Offboarding.",
        "formula": "Count of distinct filtered cases where workflow = OFFBOARDING.",
    },
    {
        "metric": "Open cases",
        "definition": "Filtered cases that are not Closed.",
        "formula": "Count of distinct filtered cases where status is OPEN or IN_PROGRESS.",
    },
    {
        "metric": "Open and overdue cases",
        "definition": "Open cases with at least one overdue required lifecycle item, task, or open exception.",
        "formula": "Distinct open cases with an incomplete record whose due date is before the control as-of date.",
    },
    {
        "metric": "SLA compliance",
        "definition": "Required lifecycle control items due by the control as-of date that were completed on or before their deadline.",
        "formula": "On-time eligible items / all eligible items. Displays Not available when no item is eligible.",
    },
    {
        "metric": "High-risk exceptions",
        "definition": "Open exceptions with High or Critical severity for filtered cases.",
        "formula": "Count of open filtered exceptions where severity is HIGH or CRITICAL.",
    },
    {
        "metric": "Missing approvals",
        "definition": "Required onboarding lifecycle controls still waiting for manager approval.",
        "formula": "Count of required onboarding items where requires_approval = 1 and approval_status = PENDING.",
    },
    {
        "metric": "Average completion time",
        "definition": "Average elapsed calendar days from case creation to recorded closure.",
        "formula": "Average of closed_at - created_at for currently closed cases with both timestamps; coverage is shown separately.",
    },
    {
        "metric": "Access remaining after termination",
        "definition": "Application, building, or market-data access still pending removal after an offboarding effective date.",
        "formula": "Count of pending access items where workflow = OFFBOARDING and effective date is before the control as-of date.",
    },
    {
        "metric": "Outstanding equipment",
        "definition": "Hardware still pending return after an offboarding effective date.",
        "formula": "Count of pending hardware items where workflow = OFFBOARDING and effective date is before the control as-of date.",
    },
    {
        "metric": "Fictional one-time cost",
        "definition": "Configured fictional one-time cost for required lifecycle controls in the filtered population.",
        "formula": "Sum of one_time_cost for required items that are not marked Not required.",
    },
    {
        "metric": "Fictional monthly subscription exposure",
        "definition": "Configured fictional monthly application and subscription cost in the filtered population.",
        "formula": "Sum of monthly_cost for required items that are not marked Not required.",
    },
    {
        "metric": "Potential avoidable fictional cost",
        "definition": "Estimated post-termination subscription cost while removal remains overdue.",
        "formula": "Sum of monthly_cost / 30 × calendar days overdue for pending offboarding subscription items.",
    },
]


def _iso_date(value: str | date, label: str) -> str:
    raw = value.isoformat() if isinstance(value, date) else value
    try:
        return date.fromisoformat(raw).isoformat()
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a valid ISO date.") from None


def _as_dicts(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def get_filter_options(connection: sqlite3.Connection) -> dict[str, list[str]]:
    """Return stable dashboard filter choices from the current database."""
    workflows = [
        row[0]
        for row in connection.execute(
            """SELECT DISTINCT COALESCE(e.event_type, c.case_type) AS workflow
               FROM cases AS c LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
               ORDER BY workflow"""
        )
    ]
    values = {
        "workflows": workflows,
        "teams": [row[0] for row in connection.execute("SELECT DISTINCT team FROM people WHERE team IS NOT NULL ORDER BY team")],
        "locations": [row[0] for row in connection.execute("SELECT DISTINCT location FROM people WHERE location IS NOT NULL ORDER BY location")],
        "owners": [row[0] for row in connection.execute("SELECT person_id FROM people WHERE role IN ('OPERATIONS', 'MANAGER') ORDER BY full_name")],
        "statuses": [row[0] for row in connection.execute("SELECT DISTINCT status FROM cases ORDER BY status")],
        "risks": [row[0] for row in connection.execute("SELECT DISTINCT risk_level FROM cases ORDER BY risk_level")],
    }
    return values


def _scoped_cases(
    connection: sqlite3.Connection, filters: ReportFilters
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    parameters: list[str] = []
    choices = (
        ("COALESCE(e.event_type, c.case_type)", filters.workflows),
        ("subject.team", filters.teams),
        ("subject.location", filters.locations),
        ("c.owner_id", filters.owners),
        ("c.status", filters.statuses),
        ("c.risk_level", filters.risks),
    )
    for expression, selected in choices:
        if selected:
            clauses.append(f"{expression} IN ({', '.join('?' for _ in selected)})")
            parameters.extend(selected)
    if filters.date_from:
        clauses.append("c.effective_date >= ?")
        parameters.append(_iso_date(filters.date_from, "Start date"))
    if filters.date_to:
        clauses.append("c.effective_date <= ?")
        parameters.append(_iso_date(filters.date_to, "End date"))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    cases = _as_dicts(
        connection.execute(
            f"""SELECT c.case_id, c.case_type,
                       COALESCE(e.event_type, c.case_type) AS workflow,
                       e.event_type AS lifecycle_event_type,
                       r.discrepancy_type,
                       c.title, c.status, c.risk_level, c.effective_date,
                       c.created_at, c.closed_at, c.subject_person_id,
                       subject.full_name AS subject_name, subject.team, subject.location,
                       c.owner_id, owner.full_name AS owner_name
                FROM cases AS c
                LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
                LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
                JOIN people AS subject ON subject.person_id = c.subject_person_id
                JOIN people AS owner ON owner.person_id = c.owner_id
                {where}
                ORDER BY c.effective_date DESC, c.case_id DESC""",
            parameters,
        )
    )
    for case in cases:
        case["workflow_label"] = case_workflow_label(
            case["case_type"],
            lifecycle_event_type=case["lifecycle_event_type"],
            discrepancy_type=case["discrepancy_type"],
        )
    return cases


def _rows_for_cases(
    connection: sqlite3.Connection,
    query: str,
    case_ids: list[str],
    extra_parameters: tuple[Any, ...] = (),
) -> list[dict[str, Any]]:
    if not case_ids:
        return []
    placeholders = ", ".join("?" for _ in case_ids)
    return _as_dicts(connection.execute(query.format(case_ids=placeholders), (*case_ids, *extra_parameters)))


def build_management_report(
    connection: sqlite3.Connection,
    *,
    filters: ReportFilters | None = None,
    as_of: str | date,
) -> dict[str, Any]:
    """Build one reconciled reporting dataset for the UI and Excel export."""
    selected = filters or ReportFilters()
    as_of_date = _iso_date(as_of, "Control as-of date")
    cases = _scoped_cases(connection, selected)
    case_ids = [item["case_id"] for item in cases]

    lifecycle_items = _rows_for_cases(
        connection,
        """SELECT i.*, e.event_type, c.effective_date, c.status AS case_status,
                  c.title AS case_title, p.full_name AS owner_name
           FROM lifecycle_items AS i
           JOIN lifecycle_events AS e ON e.event_id = i.event_id
           JOIN cases AS c ON c.case_id = i.case_id
           JOIN people AS p ON p.person_id = c.owner_id
           WHERE i.case_id IN ({case_ids}) ORDER BY i.case_id, i.item_type""",
        case_ids,
    )
    tasks = _rows_for_cases(
        connection,
        """SELECT t.*, c.title AS case_title, p.full_name AS owner_name
           FROM tasks AS t JOIN cases AS c ON c.case_id = t.case_id
           JOIN people AS p ON p.person_id = t.owner_id
           WHERE t.case_id IN ({case_ids}) ORDER BY t.due_date, t.task_id""",
        case_ids,
    )
    approvals = _rows_for_cases(
        connection,
        """SELECT a.*, c.title AS case_title, p.full_name AS approver_name
           FROM approvals AS a JOIN cases AS c ON c.case_id = a.case_id
           JOIN people AS p ON p.person_id = a.approver_id
           WHERE a.case_id IN ({case_ids}) ORDER BY a.created_at, a.approval_id""",
        case_ids,
    )
    exceptions = _rows_for_cases(
        connection,
        """SELECT x.*, c.title AS case_title, p.full_name AS owner_name
           FROM exceptions AS x JOIN cases AS c ON c.case_id = x.case_id
           JOIN people AS p ON p.person_id = x.owner_id
           WHERE x.case_id IN ({case_ids}) ORDER BY x.due_date, x.exception_id""",
        case_ids,
    )
    audit_history = _rows_for_cases(
        connection,
        """SELECT a.* FROM audit_events AS a WHERE a.case_id IN ({case_ids})
           ORDER BY a.occurred_at DESC, a.audit_id DESC""",
        case_ids,
    )

    workflow_by_case = {case["case_id"]: case["workflow_label"] for case in cases}
    for collection in (lifecycle_items, tasks, approvals, exceptions, audit_history):
        for row in collection:
            row["workflow_label"] = workflow_by_case.get(
                row["case_id"], "Application-wide event"
            )

    required_items = [item for item in lifecycle_items if item["is_required"] and item["status"] != "NOT_REQUIRED"]
    eligible_items = [item for item in required_items if item["due_date"] <= as_of_date]
    on_time_items = [
        item for item in eligible_items
        if item["completed_at"] and item["completed_at"][:10] <= item["due_date"]
    ]
    lifecycle_overdue = [item for item in required_items if item["status"] != "COMPLETE" and item["due_date"] < as_of_date]
    task_overdue = [item for item in tasks if item["status"] != "COMPLETE" and item["due_date"] < as_of_date]
    exception_overdue = [item for item in exceptions if item["status"] == "OPEN" and item["due_date"] < as_of_date]
    overdue_case_ids = {item["case_id"] for item in (*lifecycle_overdue, *task_overdue, *exception_overdue)}
    overdue_case_ids &= {case["case_id"] for case in cases if case["status"] != "CLOSED"}

    high_risk = [item for item in exceptions if item["status"] == "OPEN" and item["severity"] in {"HIGH", "CRITICAL"}]
    missing_approvals = [
        item for item in required_items
        if item["event_type"] == "ONBOARDING" and item["requires_approval"] and item["approval_status"] == "PENDING"
    ]
    access_remaining = [
        item for item in required_items
        if item["event_type"] == "OFFBOARDING"
        and item["effective_date"] < as_of_date
        and item["item_type"] in {"APPLICATION_ACCESS", "BUILDING_ACCESS", "MARKET_DATA"}
        and item["status"] == "PENDING"
    ]
    equipment_remaining = [
        item for item in required_items
        if item["event_type"] == "OFFBOARDING"
        and item["effective_date"] < as_of_date
        and item["item_type"] == "HARDWARE"
        and item["status"] == "PENDING"
    ]
    completed_durations = []
    for item in cases:
        if item["status"] == "CLOSED" and item["closed_at"]:
            created = datetime.fromisoformat(item["created_at"])
            closed = datetime.fromisoformat(item["closed_at"])
            completed_durations.append(max((closed - created).total_seconds() / 86_400, 0.0))

    case_details = []
    for case in cases:
        case_id = case["case_id"]
        case_details.append(
            {
                **case,
                "open_tasks": sum(row["case_id"] == case_id and row["status"] != "COMPLETE" for row in tasks),
                "pending_approvals": sum(row["case_id"] == case_id and row["decision"] == "PENDING" for row in approvals)
                + sum(row["case_id"] == case_id and row["requires_approval"] and row["approval_status"] == "PENDING" for row in lifecycle_items),
                "open_exceptions": sum(row["case_id"] == case_id and row["status"] == "OPEN" for row in exceptions),
                "overdue": "Yes" if case_id in overdue_case_ids else "No",
            }
        )

    overdue_records = [
        {"record_type": "Lifecycle item", "record_id": row["item_id"], "case_id": row["case_id"], "workflow_label": row["workflow_label"], "title": row["item_name"], "owner": row["owner_name"], "due_date": row["due_date"], "status": row["status"], "days_overdue": (date.fromisoformat(as_of_date) - date.fromisoformat(row["due_date"])).days}
        for row in lifecycle_overdue
    ] + [
        {"record_type": "Task", "record_id": row["task_id"], "case_id": row["case_id"], "workflow_label": row["workflow_label"], "title": row["title"], "owner": row["owner_name"], "due_date": row["due_date"], "status": row["status"], "days_overdue": (date.fromisoformat(as_of_date) - date.fromisoformat(row["due_date"])).days}
        for row in task_overdue
    ]

    monthly_exposure = sum(float(item["monthly_cost"]) for item in required_items)
    avoidable_cost = sum(
        float(item["monthly_cost"])
        / 30
        * (date.fromisoformat(as_of_date) - date.fromisoformat(item["due_date"])).days
        for item in access_remaining
        if item["monthly_cost"] and item["due_date"] < as_of_date
    )
    closed_cases = [item for item in cases if item["status"] == "CLOSED"]
    metrics = {
        "onboarding_cases": sum(item["workflow"] == "ONBOARDING" for item in cases),
        "offboarding_cases": sum(item["workflow"] == "OFFBOARDING" for item in cases),
        "open_cases": sum(item["status"] != "CLOSED" for item in cases),
        "overdue_cases": len(overdue_case_ids),
        "sla_compliance": len(on_time_items) / len(eligible_items) if eligible_items else None,
        "sla_on_time": len(on_time_items),
        "sla_eligible": len(eligible_items),
        "high_risk_exceptions": len(high_risk),
        "missing_approvals": len(missing_approvals),
        "average_completion_days": sum(completed_durations) / len(completed_durations) if completed_durations else None,
        "completion_coverage": len(completed_durations),
        "closed_cases": len(closed_cases),
        "access_remaining": len(access_remaining),
        "outstanding_equipment": len(equipment_remaining),
        "fictional_one_time_cost": sum(float(item["one_time_cost"]) for item in required_items),
        "fictional_monthly_cost": monthly_exposure,
        "fictional_avoidable_cost": avoidable_cost,
    }
    drilldowns = {
        "All filtered cases": {item["case_id"] for item in cases},
        "Open cases": {item["case_id"] for item in cases if item["status"] != "CLOSED"},
        "Open and overdue cases": overdue_case_ids,
        "High-risk exceptions": {item["case_id"] for item in high_risk},
        "Missing approvals": {item["case_id"] for item in missing_approvals},
        "Access remaining after termination": {item["case_id"] for item in access_remaining},
        "Outstanding equipment": {item["case_id"] for item in equipment_remaining},
    }
    return {
        "as_of": as_of_date,
        "filters": selected,
        "metrics": metrics,
        "case_details": case_details,
        "open_exceptions": [item for item in exceptions if item["status"] == "OPEN"],
        "overdue_tasks": overdue_records,
        "control_evidence": lifecycle_items + approvals,
        "audit_history": audit_history,
        "metric_definitions": METRIC_DEFINITIONS,
        "drilldowns": drilldowns,
    }
