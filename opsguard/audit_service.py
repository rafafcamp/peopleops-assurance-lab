"""Append-only audit history for important PeopleOps Assurance Lab actions."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from opsguard.workflow_labels import case_workflow_label


def utc_now() -> str:
    """Return an unambiguous ISO timestamp in Coordinated Universal Time."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_audit_event(
    connection: sqlite3.Connection,
    *,
    case_id: str | None,
    entity_type: str,
    entity_id: str,
    action: str,
    actor_id: str,
    details: dict[str, Any] | None = None,
    occurred_at: str | None = None,
) -> int:
    """Add one permanent audit event within the caller's transaction."""
    cursor = connection.execute(
        """INSERT INTO audit_events
           (case_id, entity_type, entity_id, action, actor_id, details, occurred_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            case_id,
            entity_type.upper(),
            entity_id,
            action.upper(),
            actor_id,
            json.dumps(details or {}, sort_keys=True),
            occurred_at or utc_now(),
        ),
    )
    return int(cursor.lastrowid)


def list_audit_events(
    connection: sqlite3.Connection,
    *,
    case_id: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Return newest audit events, optionally for one case."""
    if limit < 1 or limit > 2_000:
        raise ValueError("Audit limit must be between 1 and 2,000")

    query = """SELECT a.audit_id, a.case_id, a.entity_type, a.entity_id, a.action,
                      a.actor_id, a.details, a.occurred_at, c.case_type,
                      e.event_type AS lifecycle_event_type, r.discrepancy_type
               FROM audit_events AS a
               LEFT JOIN cases AS c ON c.case_id = a.case_id
               LEFT JOIN lifecycle_events AS e ON e.case_id = a.case_id
               LEFT JOIN capacity_reconciliations AS r ON r.case_id = a.case_id"""
    parameters: list[Any] = []
    if case_id:
        query += " WHERE a.case_id = ?"
        parameters.append(case_id)
    query += " ORDER BY a.audit_id DESC LIMIT ?"
    parameters.append(limit)
    events = [dict(row) for row in connection.execute(query, parameters).fetchall()]
    for event in events:
        event["workflow_label"] = case_workflow_label(
            event["case_type"],
            lifecycle_event_type=event["lifecycle_event_type"],
            discrepancy_type=event["discrepancy_type"],
        )
    return events
