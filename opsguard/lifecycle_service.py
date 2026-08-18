"""Deterministic employee onboarding and offboarding controls."""

from __future__ import annotations

import sqlite3
from contextlib import nullcontext
from datetime import date
from typing import Any

from opsguard.audit_service import record_audit_event, utc_now
from opsguard.case_service import ValidationError, create_case


ITEM_TYPES = ("HARDWARE", "APPLICATION_ACCESS", "BUILDING_ACCESS", "MARKET_DATA")
ITEM_STATUSES = ("PENDING", "COMPLETE", "NOT_REQUIRED")
APPROVAL_STATUSES = ("PENDING", "APPROVED", "REJECTED")

ITEM_DEFINITIONS = {
    "HARDWARE": {"name": "Standard laptop", "one_time_cost": 1_200.0, "monthly_cost": 0.0},
    "APPLICATION_ACCESS": {
        "name": "Core operations application",
        "one_time_cost": 0.0,
        "monthly_cost": 45.0,
    },
    "BUILDING_ACCESS": {
        "name": "Building access badge",
        "one_time_cost": 20.0,
        "monthly_cost": 0.0,
    },
    "MARKET_DATA": {
        "name": "Market-data subscription",
        "one_time_cost": 0.0,
        "monthly_cost": 180.0,
    },
}


def _require_person(connection: sqlite3.Connection, person_id: str) -> sqlite3.Row:
    person = connection.execute(
        "SELECT * FROM people WHERE person_id = ?", (person_id,)
    ).fetchone()
    if person is None:
        raise ValidationError("Acting person was not found.")
    return person


def _require_item(connection: sqlite3.Connection, item_id: str) -> sqlite3.Row:
    item = connection.execute(
        """SELECT i.*, e.event_type, c.subject_person_id
           FROM lifecycle_items AS i
           JOIN lifecycle_events AS e ON e.event_id = i.event_id
           JOIN cases AS c ON c.case_id = i.case_id
           WHERE i.item_id = ?""",
        (item_id,),
    ).fetchone()
    if item is None:
        raise ValidationError("Lifecycle item was not found.")
    return item


def _next_exception_id(connection: sqlite3.Connection) -> str:
    rows = connection.execute("SELECT exception_id FROM exceptions").fetchall()
    numbers = [
        int(row[0].removeprefix("EXC-"))
        for row in rows
        if row[0].startswith("EXC-") and row[0].removeprefix("EXC-").isdigit()
    ]
    return f"EXC-{max(numbers, default=0) + 1:04d}"


def _item_id(event_id: str, item_type: str) -> str:
    return f"ITEM-{event_id.removeprefix('EVENT-')}-{item_type}"


def _default_item_rows(
    *,
    event_id: str,
    case_id: str,
    event_type: str,
    due_date: str,
    created_at: str,
) -> list[tuple[Any, ...]]:
    rows = []
    for item_type, definition in ITEM_DEFINITIONS.items():
        requires_approval = int(
            event_type == "ONBOARDING"
            and item_type in {"APPLICATION_ACCESS", "BUILDING_ACCESS", "MARKET_DATA"}
        )
        rows.append(
            (
                _item_id(event_id, item_type),
                event_id,
                case_id,
                item_type,
                definition["name"],
                1,
                requires_approval,
                "PENDING" if requires_approval else "NOT_REQUIRED",
                "PENDING",
                due_date,
                None,
                definition["one_time_cost"],
                definition["monthly_cost"],
                created_at,
                created_at,
            )
        )
    return rows


def seed_lifecycle_items(connection: sqlite3.Connection) -> int:
    """Add default control items to existing synthetic lifecycle events once."""
    events = connection.execute(
        """SELECT e.*, c.created_at
           FROM lifecycle_events AS e
           JOIN cases AS c ON c.case_id = e.case_id
           ORDER BY e.event_id"""
    ).fetchall()
    inserted = 0
    with connection:
        for event in events:
            existing = connection.execute(
                "SELECT COUNT(*) FROM lifecycle_items WHERE event_id = ?",
                (event["event_id"],),
            ).fetchone()[0]
            if existing:
                continue
            rows = _default_item_rows(
                event_id=event["event_id"],
                case_id=event["case_id"],
                event_type=event["event_type"],
                due_date=event["due_date"],
                created_at=event["created_at"],
            )
            status_by_type = {
                "HARDWARE": event["hardware_status"],
                "APPLICATION_ACCESS": event["application_access_status"],
                "BUILDING_ACCESS": event["building_access_status"],
                "MARKET_DATA": event["market_data_status"],
            }
            adjusted_rows = []
            for row in rows:
                item_type = row[3]
                legacy_status = status_by_type[item_type]
                status = "COMPLETE" if legacy_status == "COMPLETE" else legacy_status
                approval = row[7]
                if row[6] and event["manager_approval_status"] == "APPROVED":
                    approval = "APPROVED"
                completed_at = event["due_date"] if status == "COMPLETE" else None
                adjusted_rows.append(row[:7] + (approval, status, row[9], completed_at) + row[11:])
            connection.executemany(
                """INSERT INTO lifecycle_items
                   (item_id, event_id, case_id, item_type, item_name, is_required,
                    requires_approval, approval_status, status, due_date, completed_at,
                    one_time_cost, monthly_cost, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                adjusted_rows,
            )
            inserted += len(adjusted_rows)
    return inserted


def create_lifecycle_case(
    connection: sqlite3.Connection,
    *,
    event_type: str,
    subject_person_id: str,
    owner_id: str,
    effective_date: str | date,
    risk_level: str,
    actor_id: str,
    title: str | None = None,
    manage_transaction: bool = True,
) -> str:
    """Atomically create one lifecycle case with its four standard control items."""
    normalized_event = event_type.strip().upper()
    if normalized_event not in {"ONBOARDING", "OFFBOARDING"}:
        raise ValidationError("Event type must be Onboarding or Offboarding.")
    subject = connection.execute(
        "SELECT full_name FROM people WHERE person_id = ? AND role = 'EMPLOYEE'",
        (subject_person_id,),
    ).fetchone()
    if subject is None:
        raise ValidationError("Select a fictional employee for the lifecycle case.")
    effective = effective_date.isoformat() if isinstance(effective_date, date) else effective_date
    try:
        effective = date.fromisoformat(effective).isoformat()
    except (TypeError, ValueError):
        raise ValidationError("Effective date must be a valid date.") from None

    clean_title = (title or f"{normalized_event.title()} control review — {subject['full_name']}").strip()
    if len(clean_title) < 3 or len(clean_title) > 160:
        raise ValidationError("Lifecycle case title must be between 3 and 160 characters.")

    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        case_id = create_case(
            connection,
            case_type="EMPLOYEE_LIFECYCLE",
            title=clean_title,
            subject_person_id=subject_person_id,
            risk_level=risk_level,
            owner_id=owner_id,
            effective_date=effective,
            actor_id=actor_id,
            manage_transaction=False,
        )
        event_number = case_id.removeprefix("CASE-")
        event_id = f"EVENT-{event_number}"
        timestamp = utc_now()
        connection.execute(
            """INSERT INTO lifecycle_events
               (event_id, case_id, event_type, manager_approval_status, hardware_status,
                application_access_status, building_access_status, market_data_status,
                monthly_cost, due_date)
               VALUES (?, ?, ?, 'PENDING', 'PENDING', 'PENDING', 'PENDING',
                       'PENDING', 225.0, ?)""",
            (event_id, case_id, normalized_event, effective),
        )
        connection.executemany(
            """INSERT INTO lifecycle_items
               (item_id, event_id, case_id, item_type, item_name, is_required,
                requires_approval, approval_status, status, due_date, completed_at,
                one_time_cost, monthly_cost, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            _default_item_rows(
                event_id=event_id,
                case_id=case_id,
                event_type=normalized_event,
                due_date=effective,
                created_at=timestamp,
            ),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="LIFECYCLE_EVENT",
            entity_id=event_id,
            action="LIFECYCLE_WORKFLOW_CREATED",
            actor_id=actor_id,
            details={"event_type": normalized_event, "effective_date": effective},
        )
    return case_id


def _next_employee_identity(connection: sqlite3.Connection) -> tuple[str, str, str]:
    rows = connection.execute(
        "SELECT person_id FROM people WHERE person_id LIKE 'EMP-%'"
    ).fetchall()
    numbers = [
        int(row[0].removeprefix("EMP-"))
        for row in rows
        if row[0].removeprefix("EMP-").isdigit()
    ]
    number = max(numbers, default=0) + 1
    return (
        f"EMP-{number:03d}",
        f"E{number:04d}",
        f"employee{number:03d}@example.test",
    )


def create_fictional_employee_onboarding(
    connection: sqlite3.Connection,
    *,
    full_name: str,
    team: str,
    location: str,
    manager_id: str,
    owner_id: str,
    effective_date: str | date,
    risk_level: str,
    actor_id: str,
    title: str | None = None,
    manage_transaction: bool = True,
) -> tuple[str, str]:
    """Atomically register a fictional employee and create their onboarding workflow."""
    clean_name = " ".join(full_name.split())
    clean_team = " ".join(team.split())
    clean_location = " ".join(location.split())
    if len(clean_name) < 3 or len(clean_name) > 120 or len(clean_name.split()) < 2:
        raise ValidationError("Enter a fictional first and last name, up to 120 characters.")
    if not clean_team or len(clean_team) > 80:
        raise ValidationError("Select a fictional team.")
    if not clean_location or len(clean_location) > 80:
        raise ValidationError("Select a fictional location.")
    manager = connection.execute(
        """SELECT person_id FROM people WHERE person_id = ? AND role = 'MANAGER'
           AND is_fictional = 1""",
        (manager_id,),
    ).fetchone()
    if manager is None:
        raise ValidationError("Select a fictional manager for the new employee.")
    duplicate = connection.execute(
        "SELECT person_id FROM people WHERE lower(full_name) = lower(?)",
        (clean_name,),
    ).fetchone()
    if duplicate is not None:
        raise ValidationError(
            f"A fictional person named {clean_name} already exists as {duplicate['person_id']}."
        )
    person_id, employee_code, email = _next_employee_identity(connection)
    timestamp = utc_now()

    transaction = connection if manage_transaction else nullcontext()
    with transaction:
        connection.execute(
            """INSERT INTO people
               (person_id, employee_code, full_name, email, role, manager_id,
                is_fictional, created_at, team, location)
               VALUES (?, ?, ?, ?, 'EMPLOYEE', ?, 1, ?, ?, ?)""",
            (
                person_id,
                employee_code,
                clean_name,
                email,
                manager_id,
                timestamp,
                clean_team,
                clean_location,
            ),
        )
        record_audit_event(
            connection,
            case_id=None,
            entity_type="PERSON",
            entity_id=person_id,
            action="FICTIONAL_EMPLOYEE_CREATED",
            actor_id=actor_id,
            details={
                "role": "EMPLOYEE",
                "manager_id": manager_id,
                "team": clean_team,
                "location": clean_location,
            },
        )
        case_id = create_lifecycle_case(
            connection,
            event_type="ONBOARDING",
            subject_person_id=person_id,
            owner_id=owner_id,
            effective_date=effective_date,
            risk_level=risk_level,
            actor_id=actor_id,
            title=title,
            manage_transaction=False,
        )
    return person_id, case_id


def record_item_approval(
    connection: sqlite3.Connection,
    *,
    item_id: str,
    decision: str,
    actor_id: str,
) -> None:
    """Record the employee's assigned fictional manager decision."""
    item = _require_item(connection, item_id)
    actor = _require_person(connection, actor_id)
    normalized = decision.strip().upper()
    if normalized not in {"APPROVED", "REJECTED"}:
        raise ValidationError("Approval decision must be Approved or Rejected.")
    if not item["requires_approval"]:
        raise ValidationError("This item does not require manager approval.")
    employee = connection.execute(
        "SELECT manager_id FROM people WHERE person_id = ?", (item["subject_person_id"],)
    ).fetchone()
    if actor["role"] != "MANAGER" or actor_id != employee["manager_id"]:
        raise ValidationError("Only the employee's assigned manager can decide this approval.")
    if item["approval_status"] in {"APPROVED", "REJECTED"}:
        raise ValidationError("This lifecycle approval has already been decided.")
    with connection:
        connection.execute(
            "UPDATE lifecycle_items SET approval_status = ?, updated_at = ? WHERE item_id = ?",
            (normalized, utc_now(), item_id),
        )
        outstanding = connection.execute(
            """SELECT COUNT(*) FROM lifecycle_items
               WHERE event_id = ? AND requires_approval = 1
                     AND approval_status != 'APPROVED'""",
            (item["event_id"],),
        ).fetchone()[0]
        connection.execute(
            "UPDATE lifecycle_events SET manager_approval_status = ? WHERE event_id = ?",
            ("APPROVED" if outstanding == 0 else "PENDING", item["event_id"]),
        )
        record_audit_event(
            connection,
            case_id=item["case_id"],
            entity_type="LIFECYCLE_ITEM",
            entity_id=item_id,
            action="LIFECYCLE_APPROVAL_DECIDED",
            actor_id=actor_id,
            details={"decision": normalized, "item_type": item["item_type"]},
        )


def update_item_status(
    connection: sqlite3.Connection,
    *,
    item_id: str,
    new_status: str,
    completed_on: str | date | None,
    actor_id: str,
) -> None:
    """Record provisioning, return, or access-removal completion."""
    item = _require_item(connection, item_id)
    actor = _require_person(connection, actor_id)
    status = new_status.strip().upper()
    if status not in ITEM_STATUSES:
        raise ValidationError("Item status is invalid.")
    if actor["role"] != "OPERATIONS":
        raise ValidationError("Only a fictional operations owner can update item completion.")
    if status == "NOT_REQUIRED" and item["is_required"]:
        raise ValidationError("A required lifecycle item cannot be marked Not required.")
    if status == item["status"]:
        raise ValidationError(f"Lifecycle item is already {status}.")
    if status == "COMPLETE" and item["requires_approval"] and item["approval_status"] != "APPROVED":
        raise ValidationError("Required manager approval must be recorded before completion.")
    completed_at = None
    if status == "COMPLETE":
        if completed_on is None:
            raise ValidationError("Completion date is required.")
        raw_date = completed_on.isoformat() if isinstance(completed_on, date) else completed_on
        try:
            completed_at = date.fromisoformat(raw_date).isoformat()
        except (TypeError, ValueError):
            raise ValidationError("Completion date must be valid.") from None
    with connection:
        connection.execute(
            """UPDATE lifecycle_items
               SET status = ?, completed_at = ?, updated_at = ? WHERE item_id = ?""",
            (status, completed_at, utc_now(), item_id),
        )
        legacy_columns = {
            "HARDWARE": "hardware_status",
            "APPLICATION_ACCESS": "application_access_status",
            "BUILDING_ACCESS": "building_access_status",
            "MARKET_DATA": "market_data_status",
        }
        legacy_column = legacy_columns[item["item_type"]]
        connection.execute(
            f"UPDATE lifecycle_events SET {legacy_column} = ? WHERE event_id = ?",
            (status, item["event_id"]),
        )
        record_audit_event(
            connection,
            case_id=item["case_id"],
            entity_type="LIFECYCLE_ITEM",
            entity_id=item_id,
            action="LIFECYCLE_ITEM_STATUS_CHANGED",
            actor_id=actor_id,
            details={"from": item["status"], "to": status, "completed_on": completed_at},
        )


def sla_state(item: dict[str, Any] | sqlite3.Row, as_of: date) -> tuple[str, int]:
    """Return written SLA state and days overdue for one item."""
    if item["status"] in {"COMPLETE", "NOT_REQUIRED"}:
        return "COMPLETE", 0
    due = date.fromisoformat(item["due_date"])
    days = (as_of - due).days
    if days > 0:
        return "OVERDUE", days
    if days == 0:
        return "DUE_TODAY", 0
    return "ON_TRACK", 0


def _control_condition(item: sqlite3.Row, as_of: date) -> dict[str, Any] | None:
    state, days_overdue = sla_state(item, as_of)
    if (
        item["event_type"] == "ONBOARDING"
        and item["status"] == "COMPLETE"
        and item["requires_approval"]
        and item["approval_status"] != "APPROVED"
    ):
        return {
            "rule": "PROVISIONED_WITHOUT_APPROVAL",
            "category": "Approval control",
            "description": f"{item['item_name']} was completed without required manager approval.",
            "severity": "HIGH",
            "days_overdue": 0,
        }
    if state != "OVERDUE":
        return None
    is_offboarding_access = item["event_type"] == "OFFBOARDING" and item["item_type"] in {
        "APPLICATION_ACCESS",
        "BUILDING_ACCESS",
        "MARKET_DATA",
    }
    action = "removal/return" if item["event_type"] == "OFFBOARDING" else "provisioning"
    return {
        "rule": "OFFBOARDING_ACCESS_OVERDUE" if is_offboarding_access else "REQUIRED_ITEM_OVERDUE",
        "category": "Access removal" if is_offboarding_access else "SLA breach",
        "description": (
            f"{item['item_name']} {action} is {days_overdue} day(s) overdue."
        ),
        "severity": "CRITICAL" if is_offboarding_access else "HIGH",
        "days_overdue": days_overdue,
    }


def _escalation_level(days_overdue: int) -> int:
    if days_overdue >= 6:
        return 3
    if days_overdue >= 3:
        return 2
    if days_overdue >= 1:
        return 1
    return 0


def evaluate_lifecycle_controls(
    connection: sqlite3.Connection,
    *,
    case_id: str,
    as_of: date,
    actor_id: str = "SYSTEM",
) -> dict[str, int]:
    """Synchronize deterministic lifecycle exceptions without duplicates."""
    case = connection.execute(
        """SELECT c.owner_id, e.event_id
           FROM cases AS c
           JOIN lifecycle_events AS e ON e.case_id = c.case_id
           WHERE c.case_id = ? AND c.case_type = 'EMPLOYEE_LIFECYCLE'""",
        (case_id,),
    ).fetchone()
    if case is None:
        raise ValidationError("Employee lifecycle case was not found.")
    items = connection.execute(
        """SELECT i.*, e.event_type
           FROM lifecycle_items AS i
           JOIN lifecycle_events AS e ON e.event_id = i.event_id
           WHERE i.case_id = ? ORDER BY i.item_id""",
        (case_id,),
    ).fetchall()
    results = {"created": 0, "updated": 0, "resolved": 0}
    timestamp = utc_now()
    with connection:
        for item in items:
            finding = _control_condition(item, as_of)
            existing = connection.execute(
                """SELECT * FROM exceptions
                   WHERE case_id = ? AND source_entity_id = ? AND source_rule IS NOT NULL""",
                (case_id, item["item_id"]),
            ).fetchone()
            if finding is None:
                if existing is not None and existing["status"] == "OPEN":
                    note = "Underlying lifecycle control now passes deterministic validation."
                    connection.execute(
                        """UPDATE exceptions SET status = 'RESOLVED', resolution_note = ?,
                                  resolved_at = ?, updated_at = ? WHERE exception_id = ?""",
                        (note, timestamp, timestamp, existing["exception_id"]),
                    )
                    record_audit_event(
                        connection,
                        case_id=case_id,
                        entity_type="EXCEPTION",
                        entity_id=existing["exception_id"],
                        action="CONTROL_EXCEPTION_AUTO_RESOLVED",
                        actor_id=actor_id,
                        details={"source_item": item["item_id"]},
                    )
                    results["resolved"] += 1
                continue

            escalation = _escalation_level(finding["days_overdue"])
            if existing is None:
                exception_id = _next_exception_id(connection)
                connection.execute(
                    """INSERT INTO exceptions
                       (exception_id, case_id, category, description, severity, status,
                        owner_id, due_date, resolution_note, resolved_at, created_at,
                        updated_at, source_rule, source_entity_id, escalation_level,
                        escalated_at)
                       VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, '', NULL, ?, ?, ?, ?, ?, ?)""",
                    (
                        exception_id,
                        case_id,
                        finding["category"],
                        finding["description"],
                        finding["severity"],
                        case["owner_id"],
                        item["due_date"],
                        timestamp,
                        timestamp,
                        finding["rule"],
                        item["item_id"],
                        escalation,
                        timestamp if escalation else None,
                    ),
                )
                record_audit_event(
                    connection,
                    case_id=case_id,
                    entity_type="EXCEPTION",
                    entity_id=exception_id,
                    action="CONTROL_EXCEPTION_IDENTIFIED",
                    actor_id=actor_id,
                    details={
                        "rule": finding["rule"],
                        "severity": finding["severity"],
                        "escalation_level": escalation,
                        "source_item": item["item_id"],
                    },
                )
                results["created"] += 1
            else:
                was_resolved = existing["status"] == "RESOLVED"
                changed_escalation = escalation > existing["escalation_level"]
                connection.execute(
                    """UPDATE exceptions SET category = ?, description = ?, severity = ?,
                              status = 'OPEN', resolution_note = '', resolved_at = NULL,
                              due_date = ?, updated_at = ?, source_rule = ?,
                              escalation_level = ?, escalated_at = ?
                       WHERE exception_id = ?""",
                    (
                        finding["category"],
                        finding["description"],
                        finding["severity"],
                        item["due_date"],
                        timestamp,
                        finding["rule"],
                        escalation,
                        timestamp if changed_escalation else existing["escalated_at"],
                        existing["exception_id"],
                    ),
                )
                if was_resolved or changed_escalation:
                    record_audit_event(
                        connection,
                        case_id=case_id,
                        entity_type="EXCEPTION",
                        entity_id=existing["exception_id"],
                        action=(
                            "CONTROL_EXCEPTION_REOPENED"
                            if was_resolved
                            else "CONTROL_EXCEPTION_ESCALATED"
                        ),
                        actor_id=actor_id,
                        details={"escalation_level": escalation, "source_item": item["item_id"]},
                    )
                results["updated"] += 1
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="LIFECYCLE_EVENT",
            entity_id=case["event_id"],
            action="LIFECYCLE_CONTROLS_EVALUATED",
            actor_id=actor_id,
            details={"as_of": as_of.isoformat(), **results},
        )
    return results


def list_lifecycle_cases(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """List lifecycle cases with workflow and ownership details."""
    rows = connection.execute(
        """SELECT c.case_id, c.title, c.status, c.risk_level, c.effective_date,
                  c.owner_id, e.event_id, e.event_type, subject.full_name AS subject_name,
                  owner.full_name AS owner_name
           FROM cases AS c
           JOIN lifecycle_events AS e ON e.case_id = c.case_id
           JOIN people AS subject ON subject.person_id = c.subject_person_id
           JOIN people AS owner ON owner.person_id = c.owner_id
           ORDER BY c.case_id DESC"""
    ).fetchall()
    return [dict(row) for row in rows]


def build_lifecycle_queue(
    connection: sqlite3.Connection, *, as_of: date
) -> list[dict[str, Any]]:
    """Return one management-ready queue row per lifecycle case."""
    queue: list[dict[str, Any]] = []
    for case in list_lifecycle_cases(connection):
        items = list_lifecycle_items(connection, case_id=case["case_id"], as_of=as_of)
        required = [item for item in items if item["is_required"]]
        pending_approvals = sum(
            item["requires_approval"] and item["approval_status"] != "APPROVED"
            for item in items
        )
        access_remaining = sum(
            case["event_type"] == "OFFBOARDING"
            and date.fromisoformat(case["effective_date"]) < as_of
            and item["item_type"]
            in {"APPLICATION_ACCESS", "BUILDING_ACCESS", "MARKET_DATA"}
            and item["status"] == "PENDING"
            for item in items
        )
        outstanding_equipment = sum(
            case["event_type"] == "OFFBOARDING"
            and item["item_type"] == "HARDWARE"
            and item["status"] == "PENDING"
            for item in items
        )
        queue.append(
            {
                **case,
                "completion": f'{sum(item["status"] == "COMPLETE" for item in required)} of {len(required)}',
                "overdue_items": sum(item["sla_state"] == "OVERDUE" for item in required),
                "pending_approvals": pending_approvals,
                "access_remaining": access_remaining,
                "outstanding_equipment": outstanding_equipment,
                "avoidable_cost": round(sum(item["avoidable_cost"] for item in items), 2),
            }
        )
    return queue


def list_lifecycle_items(
    connection: sqlite3.Connection, *, case_id: str, as_of: date
) -> list[dict[str, Any]]:
    """List lifecycle items with written SLA state and avoidable cost."""
    rows = connection.execute(
        """SELECT i.*, e.event_type
           FROM lifecycle_items AS i
           JOIN lifecycle_events AS e ON e.event_id = i.event_id
           WHERE i.case_id = ? ORDER BY i.item_type""",
        (case_id,),
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        state, days_overdue = sla_state(item, as_of)
        item["sla_state"] = state
        item["days_overdue"] = days_overdue
        item["avoidable_cost"] = round(
            item["monthly_cost"] / 30 * days_overdue
            if item["event_type"] == "OFFBOARDING"
            and item["status"] == "PENDING"
            and item["item_type"] in {"APPLICATION_ACCESS", "MARKET_DATA"}
            else 0.0,
            2,
        )
        items.append(item)
    return items


def lifecycle_summary(
    connection: sqlite3.Connection, *, case_id: str, as_of: date
) -> dict[str, float | int]:
    """Return case-level completion, SLA, exception, and cost measures."""
    items = list_lifecycle_items(connection, case_id=case_id, as_of=as_of)
    required = [item for item in items if item["is_required"]]
    open_exceptions = connection.execute(
        "SELECT COUNT(*) FROM exceptions WHERE case_id = ? AND status = 'OPEN'",
        (case_id,),
    ).fetchone()[0]
    return {
        "required_items": len(required),
        "completed_items": sum(item["status"] == "COMPLETE" for item in required),
        "overdue_items": sum(item["sla_state"] == "OVERDUE" for item in required),
        "open_exceptions": int(open_exceptions),
        "one_time_cost": round(sum(item["one_time_cost"] for item in items), 2),
        "monthly_cost": round(sum(item["monthly_cost"] for item in items), 2),
        "avoidable_cost": round(sum(item["avoidable_cost"] for item in items), 2),
    }


def list_lifecycle_exceptions(
    connection: sqlite3.Connection, *, case_id: str
) -> list[dict[str, Any]]:
    """List workflow-generated and manual exceptions with escalation details."""
    rows = connection.execute(
        """SELECT e.exception_id, e.category, e.description, e.severity, e.status,
                  p.full_name AS owner, e.due_date, e.source_rule,
                  e.source_entity_id, e.escalation_level, e.escalated_at,
                  e.resolution_note
           FROM exceptions AS e
           JOIN people AS p ON p.person_id = e.owner_id
           WHERE e.case_id = ?
           ORDER BY CASE e.status WHEN 'OPEN' THEN 0 ELSE 1 END,
                    e.escalation_level DESC, e.exception_id DESC""",
        (case_id,),
    ).fetchall()
    return [dict(row) for row in rows]
