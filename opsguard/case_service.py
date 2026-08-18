"""Business operations for generic cases, tasks, approvals, and exceptions."""

from __future__ import annotations

import sqlite3
from contextlib import nullcontext
from datetime import date
from typing import Any

from opsguard.audit_service import record_audit_event, utc_now


CASE_STATUSES = ("OPEN", "IN_PROGRESS", "CLOSED")
TASK_STATUSES = ("PENDING", "IN_PROGRESS", "COMPLETE")
RISK_LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
APPROVAL_DECISIONS = ("PENDING", "APPROVED", "REJECTED")
EXCEPTION_STATUSES = ("OPEN", "RESOLVED")


class ValidationError(ValueError):
    """A clear, user-correctable business validation error."""


def _required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{label} is required.")
    return cleaned


def _choice(value: str, choices: tuple[str, ...], label: str) -> str:
    normalized = value.strip().upper()
    if normalized not in choices:
        allowed = ", ".join(choices)
        raise ValidationError(f"{label} must be one of: {allowed}.")
    return normalized


def _date(value: str | date, label: str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a valid date.") from None


def _require_record(
    connection: sqlite3.Connection,
    table: str,
    id_column: str,
    record_id: str,
    label: str,
) -> sqlite3.Row:
    allowed = {
        ("people", "person_id"),
        ("cases", "case_id"),
        ("tasks", "task_id"),
        ("approvals", "approval_id"),
        ("exceptions", "exception_id"),
    }
    if (table, id_column) not in allowed:
        raise RuntimeError("Unsupported record lookup")
    row = connection.execute(
        f"SELECT * FROM {table} WHERE {id_column} = ?", (record_id,)
    ).fetchone()
    if row is None:
        raise ValidationError(f"{label} was not found.")
    return row


def _require_role(
    connection: sqlite3.Connection,
    person_id: str,
    *,
    roles: tuple[str, ...],
    label: str,
) -> sqlite3.Row:
    person = _require_record(
        connection, "people", "person_id", person_id, label
    )
    if person["role"] not in roles or not person["is_fictional"]:
        readable = " or ".join(role.title() for role in roles)
        raise ValidationError(f"{label} must be a fictional {readable} person.")
    return person


def _next_id(connection: sqlite3.Connection, table: str, id_column: str, prefix: str) -> str:
    allowed = {
        ("cases", "case_id", "CASE"),
        ("tasks", "task_id", "TASK"),
        ("approvals", "approval_id", "APR"),
        ("exceptions", "exception_id", "EXC"),
    }
    if (table, id_column, prefix) not in allowed:
        raise RuntimeError("Unsupported identifier sequence")
    rows = connection.execute(
        f"SELECT {id_column} FROM {table} WHERE {id_column} LIKE ?",
        (f"{prefix}-%",),
    ).fetchall()
    numbers = []
    for row in rows:
        suffix = row[0].removeprefix(f"{prefix}-")
        if suffix.isdigit():
            numbers.append(int(suffix))
    return f"{prefix}-{max(numbers, default=0) + 1:04d}"


def create_case(
    connection: sqlite3.Connection,
    *,
    case_type: str,
    title: str,
    subject_person_id: str,
    risk_level: str,
    owner_id: str,
    effective_date: str | date,
    actor_id: str,
    manage_transaction: bool = True,
    workflow_managed: bool = False,
) -> str:
    """Create an open case and its audit event in one transaction."""
    clean_type = _required(case_type, "Case type").upper().replace(" ", "_")
    if clean_type == "CAPACITY_COMPLIANCE" and not workflow_managed:
        raise ValidationError(
            "Workforce compliance cases must be created by reconciling accepted capacity "
            "and timecard files. Open Workforce compliance and run a reconciliation."
        )
    clean_title = _required(title, "Title")
    clean_risk = _choice(risk_level, RISK_LEVELS, "Risk level")
    clean_date = _date(effective_date, "Effective date")
    _require_record(connection, "people", "person_id", subject_person_id, "Subject person")
    _require_role(
        connection, owner_id, roles=("OPERATIONS",), label="Owner"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    case_id = _next_id(connection, "cases", "case_id", "CASE")
    created_at = utc_now()

    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        connection.execute(
            """INSERT INTO cases
               (case_id, case_type, title, subject_person_id, status, risk_level,
                owner_id, effective_date, created_at)
               VALUES (?, ?, ?, ?, 'OPEN', ?, ?, ?, ?)""",
            (
                case_id,
                clean_type,
                clean_title,
                subject_person_id,
                clean_risk,
                owner_id,
                clean_date,
                created_at,
            ),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="CASE",
            entity_id=case_id,
            action="CASE_CREATED",
            actor_id=actor_id,
            details={
                "case_type": clean_type,
                "risk_level": clean_risk,
                "status": "OPEN",
                "title": clean_title,
            },
        )
    return case_id


def get_case_closure_readiness(
    connection: sqlite3.Connection, *, case_id: str
) -> dict[str, Any]:
    """Return one deterministic explanation of whether a case may be closed."""
    case = _require_record(connection, "cases", "case_id", case_id, "Case")
    tasks = [
        dict(row)
        for row in connection.execute(
            """SELECT task_id, title, status, due_date FROM tasks
               WHERE case_id = ? AND status != 'COMPLETE' ORDER BY due_date, task_id""",
            (case_id,),
        ).fetchall()
    ]
    approvals = [
        dict(row)
        for row in connection.execute(
            """SELECT approval_id, summary, decision FROM approvals
               WHERE case_id = ? AND decision != 'APPROVED'
               ORDER BY approval_id""",
            (case_id,),
        ).fetchall()
    ]
    critical_exceptions = [
        dict(row)
        for row in connection.execute(
            """SELECT exception_id, category, severity, due_date FROM exceptions
               WHERE case_id = ? AND status = 'OPEN' AND severity = 'CRITICAL'
               ORDER BY due_date, exception_id""",
            (case_id,),
        ).fetchall()
    ]
    noncritical_exceptions = [
        dict(row)
        for row in connection.execute(
            """SELECT exception_id, category, severity, due_date FROM exceptions
               WHERE case_id = ? AND status = 'OPEN' AND severity != 'CRITICAL'
               ORDER BY due_date, exception_id""",
            (case_id,),
        ).fetchall()
    ]
    lifecycle_items = [
        dict(row)
        for row in connection.execute(
            """SELECT item_id, item_name, status, requires_approval, approval_status,
                      due_date
               FROM lifecycle_items WHERE case_id = ? AND is_required = 1
               ORDER BY item_id""",
            (case_id,),
        ).fetchall()
    ]
    incomplete_lifecycle = [
        item for item in lifecycle_items if item["status"] != "COMPLETE"
    ]
    lifecycle_approvals = [
        item
        for item in lifecycle_items
        if item["requires_approval"] and item["approval_status"] != "APPROVED"
    ]
    capacity_record = None
    capacity_corrections: list[dict[str, Any]] = []
    if case["case_type"] == "CAPACITY_COMPLIANCE":
        capacity_row = connection.execute(
            """SELECT reconciliation_id, discrepancy_type FROM capacity_reconciliations
               WHERE case_id = ?""",
            (case_id,),
        ).fetchone()
        if capacity_row is not None:
            capacity_record = dict(capacity_row)
            capacity_corrections = [
                dict(row)
                for row in connection.execute(
                    """SELECT correction_id, resolution_type, corrected_hours, evidence,
                              created_at
                       FROM capacity_corrections WHERE reconciliation_id = ?
                       ORDER BY created_at DESC, correction_id DESC""",
                    (capacity_row["reconciliation_id"],),
                ).fetchall()
            ]

    blockers: list[dict[str, str]] = []
    if case["status"] == "CLOSED":
        blockers.append(
            {
                "area": "Case controls",
                "entity_id": case_id,
                "message": "The case is already closed.",
            }
        )
    blockers.extend(
        {
            "area": "Tasks",
            "entity_id": str(item["task_id"]),
            "message": f"Complete task {item['task_id']}: {item['title']}",
        }
        for item in tasks
    )
    blockers.extend(
        {
            "area": "Approvals",
            "entity_id": str(item["approval_id"]),
            "message": (
                f"Obtain approval {item['approval_id']}: {item['summary']} "
                f"(currently {str(item['decision']).title()})"
            ),
        }
        for item in approvals
    )
    blockers.extend(
        {
            "area": "Exceptions",
            "entity_id": str(item["exception_id"]),
            "message": (
                f"Resolve critical exception {item['exception_id']}: {item['category']}"
            ),
        }
        for item in critical_exceptions
    )
    blockers.extend(
        {
            "area": "Lifecycle controls",
            "entity_id": str(item["item_id"]),
            "message": (
                f"Complete required lifecycle item {item['item_id']}: {item['item_name']}"
            ),
        }
        for item in incomplete_lifecycle
    )
    blockers.extend(
        {
            "area": "Lifecycle controls",
            "entity_id": str(item["item_id"]),
            "message": (
                f"Approve lifecycle item {item['item_id']}: {item['item_name']}"
            ),
        }
        for item in lifecycle_approvals
    )
    if case["case_type"] == "CAPACITY_COMPLIANCE":
        if capacity_record is None:
            blockers.append(
                {
                    "area": "Workforce compliance evidence",
                    "entity_id": case_id,
                    "message": (
                        "This workforce compliance case is not linked to a reconciliation "
                        "record and cannot be closed."
                    ),
                }
            )
        elif not capacity_corrections:
            blockers.append(
                {
                    "area": "Workforce compliance evidence",
                    "entity_id": str(capacity_record["reconciliation_id"]),
                    "message": (
                        "Confirm the discrepancy correction and record synthetic evidence "
                        f"for {capacity_record['reconciliation_id']}."
                    ),
                }
            )
        blockers.extend(
            {
                "area": "Workforce compliance evidence",
                "entity_id": str(item["exception_id"]),
                "message": (
                    f"Resolve workforce compliance exception {item['exception_id']}: "
                    f"{item['category']}"
                ),
            }
            for item in noncritical_exceptions
        )
    return {
        "case_id": case_id,
        "case_status": str(case["status"]),
        "eligible": not blockers,
        "blockers": blockers,
        "open_tasks": tasks,
        "outstanding_approvals": approvals,
        "critical_exceptions": critical_exceptions,
        "other_open_exceptions": noncritical_exceptions,
        "required_lifecycle_items": lifecycle_items,
        "incomplete_lifecycle_items": incomplete_lifecycle,
        "pending_lifecycle_approvals": lifecycle_approvals,
        "capacity_record": capacity_record,
        "capacity_corrections": capacity_corrections,
    }


def change_case_status(
    connection: sqlite3.Connection, *, case_id: str, new_status: str, actor_id: str
) -> None:
    """Change status while enforcing the shared deterministic closure rule."""
    case = _require_record(connection, "cases", "case_id", case_id, "Case")
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    status = _choice(new_status, CASE_STATUSES, "Case status")
    if status == case["status"]:
        raise ValidationError(f"Case is already {status}.")
    if status == "CLOSED":
        readiness = get_case_closure_readiness(connection, case_id=case_id)
        if not readiness["eligible"]:
            categories = {item["area"] for item in readiness["blockers"]}
            instructions: list[str] = []
            if "Tasks" in categories:
                instructions.append("Complete all open tasks")
            if "Approvals" in categories:
                instructions.append("obtain all outstanding approvals")
            if "Exceptions" in categories:
                instructions.append("resolve all critical exceptions")
            if "Lifecycle controls" in categories:
                instructions.append(
                    "complete all required lifecycle items and approvals"
                )
            if "Workforce compliance evidence" in categories:
                instructions.append(
                    "confirm the discrepancy correction and resolve its control evidence"
                )
            raise ValidationError(
                "Case cannot be closed: " + "; ".join(instructions) + "."
            )

    with connection:
        closed_at = utc_now() if status == "CLOSED" else None
        connection.execute(
            "UPDATE cases SET status = ?, closed_at = ? WHERE case_id = ?",
            (status, closed_at, case_id),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="CASE",
            entity_id=case_id,
            action="CASE_STATUS_CHANGED",
            actor_id=actor_id,
            details={"from": case["status"], "to": status},
        )


def reassign_case(
    connection: sqlite3.Connection, *, case_id: str, owner_id: str, actor_id: str
) -> None:
    """Assign a different fictional operations owner to a case."""
    case = _require_record(connection, "cases", "case_id", case_id, "Case")
    _require_role(
        connection, owner_id, roles=("OPERATIONS",), label="Owner"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    if owner_id == case["owner_id"]:
        raise ValidationError("The selected person already owns this case.")
    with connection:
        connection.execute("UPDATE cases SET owner_id = ? WHERE case_id = ?", (owner_id, case_id))
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="CASE",
            entity_id=case_id,
            action="CASE_REASSIGNED",
            actor_id=actor_id,
            details={"from": case["owner_id"], "to": owner_id},
        )


def add_task(
    connection: sqlite3.Connection,
    *,
    case_id: str,
    title: str,
    owner_id: str,
    due_date: str | date,
    actor_id: str,
    manage_transaction: bool = True,
) -> str:
    """Add an owned and dated task to a case."""
    _require_record(connection, "cases", "case_id", case_id, "Case")
    _require_role(
        connection, owner_id, roles=("OPERATIONS",), label="Owner"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    clean_title = _required(title, "Task title")
    clean_due_date = _date(due_date, "Task deadline")
    task_id = _next_id(connection, "tasks", "task_id", "TASK")
    timestamp = utc_now()
    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        connection.execute(
            """INSERT INTO tasks
               (task_id, case_id, title, owner_id, due_date, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?)""",
            (task_id, case_id, clean_title, owner_id, clean_due_date, timestamp, timestamp),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="TASK",
            entity_id=task_id,
            action="TASK_CREATED",
            actor_id=actor_id,
            details={"due_date": clean_due_date, "owner_id": owner_id, "title": clean_title},
        )
    return task_id


def change_task_status(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    new_status: str,
    actor_id: str,
    manage_transaction: bool = True,
) -> None:
    """Update task progress and audit the transition."""
    task = _require_record(connection, "tasks", "task_id", task_id, "Task")
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    status = _choice(new_status, TASK_STATUSES, "Task status")
    if status == task["status"]:
        raise ValidationError(f"Task is already {status}.")
    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        completed_at = utc_now() if status == "COMPLETE" else None
        connection.execute(
            """UPDATE tasks
               SET status = ?, updated_at = ?, completed_at = ?
               WHERE task_id = ?""",
            (status, utc_now(), completed_at, task_id),
        )
        record_audit_event(
            connection,
            case_id=task["case_id"],
            entity_type="TASK",
            entity_id=task_id,
            action="TASK_STATUS_CHANGED",
            actor_id=actor_id,
            details={"from": task["status"], "to": status},
        )


def request_approval(
    connection: sqlite3.Connection,
    *,
    case_id: str,
    summary: str,
    approver_id: str,
    actor_id: str,
) -> str:
    """Create a pending human approval request."""
    _require_record(connection, "cases", "case_id", case_id, "Case")
    _require_role(
        connection, approver_id, roles=("MANAGER",), label="Approver"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    clean_summary = _required(summary, "Approval summary")
    approval_id = _next_id(connection, "approvals", "approval_id", "APR")
    with connection:
        connection.execute(
            """INSERT INTO approvals
               (approval_id, case_id, summary, approver_id, decision, comments,
                created_at, decided_at)
               VALUES (?, ?, ?, ?, 'PENDING', '', ?, NULL)""",
            (approval_id, case_id, clean_summary, approver_id, utc_now()),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="APPROVAL",
            entity_id=approval_id,
            action="APPROVAL_REQUESTED",
            actor_id=actor_id,
            details={"approver_id": approver_id, "summary": clean_summary},
        )
    return approval_id


def decide_approval(
    connection: sqlite3.Connection,
    *,
    approval_id: str,
    decision: str,
    comments: str,
    actor_id: str,
) -> None:
    """Record a human approval or rejection once."""
    approval = _require_record(
        connection, "approvals", "approval_id", approval_id, "Approval"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    clean_decision = _choice(decision, ("APPROVED", "REJECTED"), "Decision")
    clean_comments = comments.strip()
    if approval["decision"] != "PENDING":
        raise ValidationError("This approval has already been decided.")
    if actor_id != approval["approver_id"]:
        raise ValidationError("Only the assigned approver can decide this request.")
    if clean_decision == "REJECTED" and not clean_comments:
        raise ValidationError("A rejection requires an explanation.")
    decided_at = utc_now()
    with connection:
        connection.execute(
            """UPDATE approvals
               SET decision = ?, comments = ?, decided_at = ?
               WHERE approval_id = ?""",
            (clean_decision, clean_comments, decided_at, approval_id),
        )
        record_audit_event(
            connection,
            case_id=approval["case_id"],
            entity_type="APPROVAL",
            entity_id=approval_id,
            action="APPROVAL_DECIDED",
            actor_id=actor_id,
            details={"comments": clean_comments, "decision": clean_decision},
        )


def add_exception(
    connection: sqlite3.Connection,
    *,
    case_id: str,
    category: str,
    description: str,
    severity: str,
    owner_id: str,
    due_date: str | date,
    actor_id: str,
    manage_transaction: bool = True,
) -> str:
    """Record an owned control exception with a resolution deadline."""
    _require_record(connection, "cases", "case_id", case_id, "Case")
    _require_role(
        connection, owner_id, roles=("OPERATIONS",), label="Owner"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    clean_category = _required(category, "Exception category")
    clean_description = _required(description, "Exception description")
    clean_severity = _choice(severity, RISK_LEVELS, "Severity")
    clean_due_date = _date(due_date, "Exception deadline")
    exception_id = _next_id(connection, "exceptions", "exception_id", "EXC")
    timestamp = utc_now()
    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        connection.execute(
            """INSERT INTO exceptions
               (exception_id, case_id, category, description, severity, status,
                owner_id, due_date, resolution_note, resolved_at, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, '', NULL, ?, ?)""",
            (
                exception_id,
                case_id,
                clean_category,
                clean_description,
                clean_severity,
                owner_id,
                clean_due_date,
                timestamp,
                timestamp,
            ),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="EXCEPTION",
            entity_id=exception_id,
            action="EXCEPTION_CREATED",
            actor_id=actor_id,
            details={"category": clean_category, "severity": clean_severity},
        )
    return exception_id


def resolve_exception(
    connection: sqlite3.Connection,
    *,
    exception_id: str,
    resolution_note: str,
    actor_id: str,
    manage_transaction: bool = True,
) -> None:
    """Resolve an open exception with a mandatory explanation."""
    exception = _require_record(
        connection, "exceptions", "exception_id", exception_id, "Exception"
    )
    _require_record(connection, "people", "person_id", actor_id, "Actor")
    note = _required(resolution_note, "Resolution explanation")
    if exception["status"] == "RESOLVED":
        raise ValidationError("This exception is already resolved.")
    resolved_at = utc_now()
    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        connection.execute(
            """UPDATE exceptions
               SET status = 'RESOLVED', resolution_note = ?, resolved_at = ?, updated_at = ?
               WHERE exception_id = ?""",
            (note, resolved_at, resolved_at, exception_id),
        )
        record_audit_event(
            connection,
            case_id=exception["case_id"],
            entity_type="EXCEPTION",
            entity_id=exception_id,
            action="EXCEPTION_RESOLVED",
            actor_id=actor_id,
            details={"resolution_note": note},
        )


def list_people(
    connection: sqlite3.Connection, *, roles: tuple[str, ...] | None = None
) -> list[dict[str, Any]]:
    """List fictional people for accessible selection labels."""
    query = "SELECT person_id, full_name, role FROM people"
    parameters: list[str] = []
    if roles:
        placeholders = ", ".join("?" for _ in roles)
        query += f" WHERE role IN ({placeholders})"
        parameters.extend(roles)
    query += " ORDER BY full_name, person_id"
    return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def list_cases(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """List cases with readable people and workflow subtype evidence."""
    rows = connection.execute(
        """SELECT c.case_id, c.case_type, c.title, c.status, c.risk_level,
                  c.effective_date, subject.full_name AS subject_name,
                  owner.full_name AS owner_name,
                  e.event_type AS lifecycle_event_type,
                  r.discrepancy_type
           FROM cases AS c
           JOIN people AS subject ON subject.person_id = c.subject_person_id
           JOIN people AS owner ON owner.person_id = c.owner_id
           LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
           LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
           ORDER BY c.case_id DESC"""
    ).fetchall()
    return [dict(row) for row in rows]


def get_case(connection: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    """Return one case with readable people and workflow subtype evidence."""
    row = connection.execute(
        """SELECT c.*, subject.full_name AS subject_name, owner.full_name AS owner_name,
                  e.event_type AS lifecycle_event_type, r.discrepancy_type
           FROM cases AS c
           JOIN people AS subject ON subject.person_id = c.subject_person_id
           JOIN people AS owner ON owner.person_id = c.owner_id
           LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
           LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
           WHERE c.case_id = ?""",
        (case_id,),
    ).fetchone()
    if row is None:
        raise ValidationError("Case was not found.")
    return dict(row)


def list_case_items(
    connection: sqlite3.Connection, *, table: str, case_id: str
) -> list[dict[str, Any]]:
    """List tasks, approvals, or exceptions for one case."""
    queries = {
        "tasks": """SELECT t.task_id, t.title, p.full_name AS owner, t.due_date,
                            t.status, t.updated_at
                     FROM tasks AS t JOIN people AS p ON p.person_id = t.owner_id
                     WHERE t.case_id = ? ORDER BY t.task_id DESC""",
        "approvals": """SELECT a.approval_id, a.summary, p.full_name AS approver,
                                a.approver_id, a.decision, a.comments,
                                a.created_at, a.decided_at
                         FROM approvals AS a JOIN people AS p ON p.person_id = a.approver_id
                         WHERE a.case_id = ? ORDER BY a.approval_id DESC""",
        "exceptions": """SELECT e.exception_id, e.category, e.description, e.severity,
                                 e.status, p.full_name AS owner, e.due_date,
                                 e.resolution_note
                          FROM exceptions AS e JOIN people AS p ON p.person_id = e.owner_id
                          WHERE e.case_id = ? ORDER BY e.exception_id DESC""",
    }
    if table not in queries:
        raise ValueError("Unsupported case item type")
    return [dict(row) for row in connection.execute(queries[table], (case_id,)).fetchall()]


def get_operational_counts(connection: sqlite3.Connection) -> dict[str, int]:
    """Return Phase 2 headline counts."""
    queries = {
        "open_cases": "SELECT COUNT(*) FROM cases WHERE status != 'CLOSED'",
        "open_tasks": "SELECT COUNT(*) FROM tasks WHERE status != 'COMPLETE'",
        "pending_approvals": "SELECT COUNT(*) FROM approvals WHERE decision = 'PENDING'",
        "open_exceptions": "SELECT COUNT(*) FROM exceptions WHERE status = 'OPEN'",
    }
    return {name: int(connection.execute(query).fetchone()[0]) for name, query in queries.items()}
