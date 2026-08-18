"""Capacity/timecard reconciliation and discrepancy control logic."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from opsguard.audit_service import record_audit_event, utc_now
from opsguard.case_service import (
    ValidationError,
    add_exception,
    add_task,
    change_task_status,
    create_case,
    resolve_exception,
)


DISCREPANCY_TYPES = (
    "DUPLICATE_EXPECTED",
    "DUPLICATE_REPORTED",
    "MISSING_TIMECARD",
    "UNMATCHED_REPORTED",
    "UNDERREPORTED",
    "OVERREPORTED",
    "COMPLIANT",
)

RESOLUTION_TYPES = (
    "HOURS_CORRECTED",
    "DUPLICATE_REMOVED",
    "UNMATCHED_DISPOSITION_RECORDED",
)


def resolution_type_for(discrepancy_type: str) -> str:
    """Return the human correction action required by a discrepancy type."""
    if discrepancy_type in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED"}:
        return "DUPLICATE_REMOVED"
    if discrepancy_type == "UNMATCHED_REPORTED":
        return "UNMATCHED_DISPOSITION_RECORDED"
    return "HOURS_CORRECTED"


def _require_fictional_role(
    connection: sqlite3.Connection,
    person_id: str,
    *,
    roles: tuple[str, ...],
    label: str,
) -> sqlite3.Row:
    person = connection.execute(
        "SELECT * FROM people WHERE person_id = ?", (person_id,)
    ).fetchone()
    if person is None:
        raise ValidationError(f"{label} was not found.")
    if person["role"] not in roles or not person["is_fictional"]:
        readable = " or ".join(role.title() for role in roles)
        raise ValidationError(f"{label} must be a fictional {readable} person.")
    return person


def classify_reconciliation(
    *, expected_count: int, reported_count: int, expected_hours: float | None, reported_hours: float | None
) -> str:
    """Apply the approved discrepancy priority in a deterministic order."""
    if expected_count > 1:
        return "DUPLICATE_EXPECTED"
    if reported_count > 1:
        return "DUPLICATE_REPORTED"
    if expected_count == 1 and reported_count == 0:
        return "MISSING_TIMECARD"
    if expected_count == 0 and reported_count == 1:
        return "UNMATCHED_REPORTED"
    if expected_hours is None or reported_hours is None:
        raise ValidationError("Reconciliation hours are incomplete.")
    variance = reported_hours - expected_hours
    if variance < -0.01:
        return "UNDERREPORTED"
    if variance > 0.01:
        return "OVERREPORTED"
    return "COMPLIANT"


def discrepancy_severity(discrepancy_type: str, variance_hours: float | None) -> str | None:
    """Assign severity from discrepancy type and absolute variance."""
    if discrepancy_type == "COMPLIANT":
        return None
    if discrepancy_type in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED", "MISSING_TIMECARD", "UNMATCHED_REPORTED"}:
        return "HIGH"
    magnitude = abs(variance_hours or 0.0)
    if magnitude <= 4:
        return "LOW"
    if magnitude <= 8:
        return "MEDIUM"
    return "HIGH"


def correction_deadline(run_date: date, severity: str) -> date:
    """Return the approved calendar-day discrepancy deadline."""
    return run_date + timedelta(days={"HIGH": 2, "MEDIUM": 3, "LOW": 5}[severity])


def recovered_hours(
    *, expected_hours: float | None, original_reported_hours: float | None, corrected_hours: float
) -> float:
    """Calculate recovered underreported hours without counting over-corrections."""
    if expected_hours is None:
        return 0.0
    original = original_reported_hours or 0.0
    original_shortfall = max(expected_hours - original, 0.0)
    increase = max(corrected_hours - original, 0.0)
    return min(increase, original_shortfall)


def _next_id(connection: sqlite3.Connection, table: str, column: str, prefix: str) -> str:
    allowed = {
        ("reconciliation_runs", "run_id", "RUN"),
        ("capacity_reconciliations", "reconciliation_id", "REC"),
        ("case_notes", "note_id", "NOTE"),
        ("capacity_corrections", "correction_id", "CORR"),
    }
    if (table, column, prefix) not in allowed:
        raise RuntimeError("Unsupported capacity identifier")
    rows = connection.execute(f"SELECT {column} FROM {table}").fetchall()
    numbers = [
        int(row[0].removeprefix(f"{prefix}-"))
        for row in rows
        if row[0].startswith(f"{prefix}-") and row[0].removeprefix(f"{prefix}-").isdigit()
    ]
    return f"{prefix}-{max(numbers, default=0) + 1:05d}"


def _require_batch(connection: sqlite3.Connection, batch_id: str, data_type: str) -> None:
    row = connection.execute(
        "SELECT data_type FROM import_batches WHERE batch_id = ?", (batch_id,)
    ).fetchone()
    if row is None:
        raise ValidationError(f"Import batch {batch_id} was not found.")
    if row["data_type"] != data_type:
        raise ValidationError(f"{batch_id} is not a {data_type.lower().replace('_', ' ')} batch.")


def run_reconciliation(
    connection: sqlite3.Connection,
    *,
    expected_batch_id: str,
    reported_batch_id: str,
    owner_id: str,
    actor_id: str,
    run_date: date | None = None,
) -> str:
    """Reconcile two batches and create generic cases for every discrepancy."""
    _require_batch(connection, expected_batch_id, "EXPECTED_CAPACITY")
    _require_batch(connection, reported_batch_id, "REPORTED_TIMECARD")
    _require_fictional_role(
        connection, owner_id, roles=("OPERATIONS",), label="Owner"
    )
    _require_fictional_role(
        connection, actor_id, roles=("OPERATIONS", "MANAGER"), label="Actor"
    )
    if connection.execute(
        "SELECT 1 FROM reconciliation_runs WHERE expected_batch_id = ? AND reported_batch_id = ?",
        (expected_batch_id, reported_batch_id),
    ).fetchone():
        raise ValidationError("These two batches have already been reconciled.")

    expected_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in connection.execute(
        "SELECT * FROM expected_capacity WHERE batch_id = ? ORDER BY source_row",
        (expected_batch_id,),
    ):
        expected_groups[(row["employee_id"], row["reporting_period"])].append(dict(row))
    reported_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in connection.execute(
        "SELECT * FROM reported_timecards WHERE batch_id = ? ORDER BY source_row",
        (reported_batch_id,),
    ):
        reported_groups[(row["employee_id"], row["reporting_period"])].append(dict(row))
    if not expected_groups and not reported_groups:
        raise ValidationError("The selected batches contain no records.")

    run_day = run_date or date.today()
    run_id = _next_id(connection, "reconciliation_runs", "run_id", "RUN")
    timestamp = utc_now()
    reconciliation_number = int(
        _next_id(connection, "capacity_reconciliations", "reconciliation_id", "REC").split("-")[1]
    )
    with connection:
        connection.execute(
            """INSERT INTO reconciliation_runs
               (run_id, expected_batch_id, reported_batch_id, run_by, run_at)
               VALUES (?, ?, ?, ?, ?)""",
            (run_id, expected_batch_id, reported_batch_id, actor_id, timestamp),
        )
        for offset, key in enumerate(sorted(set(expected_groups) | set(reported_groups))):
            employee_id, reporting_period = key
            expected_rows = expected_groups.get(key, [])
            reported_rows = reported_groups.get(key, [])
            expected_hours = float(expected_rows[0]["expected_hours"]) if len(expected_rows) == 1 else None
            rate = float(expected_rows[0]["fictional_hourly_rate"]) if len(expected_rows) == 1 else None
            reported_hours = float(reported_rows[0]["reported_hours"]) if len(reported_rows) == 1 else None
            discrepancy_type = classify_reconciliation(
                expected_count=len(expected_rows),
                reported_count=len(reported_rows),
                expected_hours=expected_hours,
                reported_hours=reported_hours,
            )
            variance = (
                reported_hours - expected_hours
                if expected_hours is not None and reported_hours is not None
                else None
            )
            severity = discrepancy_severity(discrepancy_type, variance)
            billing_at_risk = 0.0
            overbilling = 0.0
            if discrepancy_type not in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED"} and expected_hours is not None and rate is not None:
                reported_for_formula = reported_hours or 0.0
                billing_at_risk = max(expected_hours - reported_for_formula, 0.0) * rate
                overbilling = max(reported_for_formula - expected_hours, 0.0) * rate

            case_id = None
            if discrepancy_type != "COMPLIANT":
                case_id = create_case(
                    connection,
                    case_type="CAPACITY_COMPLIANCE",
                    title=f"{discrepancy_type.replace('_', ' ').title()} — {employee_id} — {reporting_period}",
                    subject_person_id=employee_id,
                    risk_level=severity or "LOW",
                    owner_id=owner_id,
                    effective_date=reporting_period,
                    actor_id=actor_id,
                    manage_transaction=False,
                    workflow_managed=True,
                )
                deadline = correction_deadline(run_day, severity or "LOW")
                add_task(
                    connection,
                    case_id=case_id,
                    title="Investigate fictional capacity/timecard discrepancy",
                    owner_id=owner_id,
                    due_date=deadline,
                    actor_id=actor_id,
                    manage_transaction=False,
                )
                add_exception(
                    connection,
                    case_id=case_id,
                    category=discrepancy_type.replace("_", " ").title(),
                    description=(
                        f"Synthetic reconciliation found {discrepancy_type}. "
                        f"Expected hours: {expected_hours}; reported hours: {reported_hours}."
                    ),
                    severity=severity or "LOW",
                    owner_id=owner_id,
                    due_date=deadline,
                    actor_id=actor_id,
                    manage_transaction=False,
                )

            reconciliation_id = f"REC-{reconciliation_number + offset:05d}"
            connection.execute(
                """INSERT INTO capacity_reconciliations
                   (reconciliation_id, run_id, employee_id, reporting_period,
                    expected_record_count, reported_record_count, expected_hours,
                    reported_hours, variance_hours, discrepancy_type, severity,
                    fictional_hourly_rate, fictional_billing_at_risk,
                    fictional_overbilling_exposure, case_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (reconciliation_id, run_id, employee_id, reporting_period, len(expected_rows), len(reported_rows), expected_hours, reported_hours, variance, discrepancy_type, severity, rate, billing_at_risk, overbilling, case_id, timestamp),
            )
            record_audit_event(
                connection,
                case_id=case_id,
                entity_type="CAPACITY_RECONCILIATION",
                entity_id=reconciliation_id,
                action="CAPACITY_RECORD_RECONCILED",
                actor_id=actor_id,
                details={"discrepancy_type": discrepancy_type, "expected_batch_id": expected_batch_id, "reported_batch_id": reported_batch_id, "reporting_period": reporting_period},
            )
    return run_id


def add_case_note(
    connection: sqlite3.Connection, *, case_id: str, note: str, actor_id: str
) -> str:
    """Record an investigation note against an existing generic case."""
    cleaned = note.strip()
    if not cleaned:
        raise ValidationError("Investigation note is required.")
    if connection.execute("SELECT 1 FROM cases WHERE case_id = ?", (case_id,)).fetchone() is None:
        raise ValidationError("Case was not found.")
    if connection.execute("SELECT 1 FROM people WHERE person_id = ?", (actor_id,)).fetchone() is None:
        raise ValidationError("Author was not found.")
    note_id = _next_id(connection, "case_notes", "note_id", "NOTE")
    timestamp = utc_now()
    with connection:
        connection.execute(
            "INSERT INTO case_notes (note_id, case_id, note, author_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (note_id, case_id, cleaned, actor_id, timestamp),
        )
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="CASE_NOTE",
            entity_id=note_id,
            action="INVESTIGATION_NOTE_ADDED",
            actor_id=actor_id,
            details={"note": cleaned},
        )
    return note_id


def list_case_notes(
    connection: sqlite3.Connection, *, case_id: str
) -> list[dict[str, Any]]:
    """List investigation notes with readable fictional author names."""
    rows = connection.execute(
        """SELECT n.note_id, n.note, n.author_id, p.full_name AS author_name, n.created_at
           FROM case_notes AS n
           JOIN people AS p ON p.person_id = n.author_id
           WHERE n.case_id = ? ORDER BY n.created_at DESC, n.note_id DESC""",
        (case_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def record_correction(
    connection: sqlite3.Connection,
    *,
    reconciliation_id: str,
    corrected_hours: float,
    evidence: str,
    actor_id: str,
    resolution_type: str | None = None,
) -> str:
    """Confirm a discrepancy correction and complete its generated control work."""
    row = connection.execute(
        """SELECT r.*, c.status AS case_status FROM capacity_reconciliations AS r
           LEFT JOIN cases AS c ON c.case_id = r.case_id
           WHERE r.reconciliation_id = ?""",
        (reconciliation_id,),
    ).fetchone()
    if row is None:
        raise ValidationError("Reconciliation record was not found.")
    if row["discrepancy_type"] == "COMPLIANT":
        raise ValidationError("A compliant record does not need correction evidence.")
    if not row["case_id"]:
        raise ValidationError("This discrepancy is not linked to a case.")
    if row["case_status"] == "CLOSED":
        raise ValidationError(
            "A closed case cannot receive new correction evidence. Reopen the case first."
        )
    try:
        corrected = float(corrected_hours)
    except (TypeError, ValueError):
        raise ValidationError("Corrected hours must be a number.") from None
    if corrected < 0 or corrected > 168:
        raise ValidationError("Corrected hours must be between 0 and 168.")
    cleaned_evidence = evidence.strip()
    if not cleaned_evidence:
        raise ValidationError("Correction evidence is required.")
    _require_fictional_role(
        connection, actor_id, roles=("OPERATIONS", "MANAGER"), label="Actor"
    )
    required_resolution = resolution_type_for(row["discrepancy_type"])
    selected_resolution = (resolution_type or required_resolution).strip().upper()
    if selected_resolution not in RESOLUTION_TYPES:
        raise ValidationError("Correction resolution type is invalid.")
    if selected_resolution != required_resolution:
        raise ValidationError(
            "The selected resolution does not match this discrepancy type."
        )
    if required_resolution == "HOURS_CORRECTED" and row["expected_hours"] is not None:
        if abs(corrected - float(row["expected_hours"])) > 0.01:
            raise ValidationError(
                "Corrected hours must match expected hours before the discrepancy is confirmed."
            )
    recovered = recovered_hours(
        expected_hours=row["expected_hours"],
        original_reported_hours=row["reported_hours"],
        corrected_hours=corrected,
    )
    correction_id = _next_id(connection, "capacity_corrections", "correction_id", "CORR")
    timestamp = utc_now()
    with connection:
        connection.execute(
            """INSERT INTO capacity_corrections
               (correction_id, reconciliation_id, corrected_hours, resolution_type, recovered_hours,
                evidence, actor_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (correction_id, reconciliation_id, corrected, selected_resolution, recovered, cleaned_evidence, actor_id, timestamp),
        )
        open_tasks = connection.execute(
            """SELECT task_id FROM tasks
               WHERE case_id = ? AND status != 'COMPLETE'
                 AND title = 'Investigate fictional capacity/timecard discrepancy'""",
            (row["case_id"],),
        ).fetchall()
        for task in open_tasks:
            change_task_status(
                connection,
                task_id=task["task_id"],
                new_status="COMPLETE",
                actor_id=actor_id,
                manage_transaction=False,
            )
        open_exceptions = connection.execute(
            """SELECT exception_id FROM exceptions
               WHERE case_id = ? AND status = 'OPEN' AND category = ?""",
            (
                row["case_id"],
                str(row["discrepancy_type"]).replace("_", " ").title(),
            ),
        ).fetchall()
        for exception in open_exceptions:
            resolve_exception(
                connection,
                exception_id=exception["exception_id"],
                resolution_note=(
                    f"Correction {correction_id} confirmed: {cleaned_evidence}"
                ),
                actor_id=actor_id,
                manage_transaction=False,
            )
        record_audit_event(
            connection,
            case_id=row["case_id"],
            entity_type="CAPACITY_CORRECTION",
            entity_id=correction_id,
            action="CAPACITY_CORRECTION_RECORDED",
            actor_id=actor_id,
            details={"corrected_hours": corrected, "resolution_type": selected_resolution, "recovered_hours": recovered, "evidence": cleaned_evidence, "completed_tasks": len(open_tasks), "resolved_exceptions": len(open_exceptions)},
        )
    return correction_id


def get_capacity_case_evidence(
    connection: sqlite3.Connection, *, case_id: str
) -> dict[str, Any] | None:
    """Return reconciliation, source-file and correction evidence for one case."""
    row = connection.execute(
        """SELECT r.*, run.expected_batch_id, run.reported_batch_id, run.run_at,
                  expected.file_name AS expected_file,
                  reported.file_name AS reported_file
           FROM capacity_reconciliations AS r
           JOIN reconciliation_runs AS run ON run.run_id = r.run_id
           JOIN import_batches AS expected ON expected.batch_id = run.expected_batch_id
           JOIN import_batches AS reported ON reported.batch_id = run.reported_batch_id
           WHERE r.case_id = ?""",
        (case_id,),
    ).fetchone()
    if row is None:
        return None
    corrections = [
        dict(item)
        for item in connection.execute(
            """SELECT x.*, p.full_name AS actor_name
               FROM capacity_corrections AS x
               JOIN people AS p ON p.person_id = x.actor_id
               WHERE x.reconciliation_id = ?
               ORDER BY x.created_at DESC, x.correction_id DESC""",
            (row["reconciliation_id"],),
        ).fetchall()
    ]
    return {"reconciliation": dict(row), "corrections": corrections}


def repair_capacity_case_ownership(
    connection: sqlite3.Connection, *, actor_id: str = "OPS-001"
) -> list[str]:
    """Repair legacy capacity ownership and preserve an audit explanation."""
    _require_fictional_role(
        connection, actor_id, roles=("OPERATIONS",), label="Repair owner"
    )
    rows = connection.execute(
        """SELECT c.case_id, c.owner_id FROM cases AS c
           JOIN people AS p ON p.person_id = c.owner_id
           WHERE c.case_type = 'CAPACITY_COMPLIANCE' AND p.role != 'OPERATIONS'
           ORDER BY c.case_id"""
    ).fetchall()
    repaired: list[str] = []
    with connection:
        for row in rows:
            task_count = connection.execute(
                "UPDATE tasks SET owner_id = ? WHERE case_id = ?",
                (actor_id, row["case_id"]),
            ).rowcount
            exception_count = connection.execute(
                "UPDATE exceptions SET owner_id = ? WHERE case_id = ?",
                (actor_id, row["case_id"]),
            ).rowcount
            connection.execute(
                "UPDATE cases SET owner_id = ? WHERE case_id = ?",
                (actor_id, row["case_id"]),
            )
            record_audit_event(
                connection,
                case_id=row["case_id"],
                entity_type="CASE",
                entity_id=row["case_id"],
                action="CAPACITY_OWNERSHIP_REPAIRED",
                actor_id=actor_id,
                details={
                    "from_owner_id": row["owner_id"],
                    "to_owner_id": actor_id,
                    "tasks_reassigned": task_count,
                    "exceptions_reassigned": exception_count,
                    "reason": "Align legacy workforce compliance records to Operations ownership policy.",
                },
            )
            repaired.append(str(row["case_id"]))
    return repaired


def list_reconciliation_runs(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """List runs with their source file metadata."""
    return [
        dict(row)
        for row in connection.execute(
            """SELECT r.*, e.file_name AS expected_file, t.file_name AS reported_file,
                      p.full_name AS run_by_name
               FROM reconciliation_runs AS r
               JOIN import_batches AS e ON e.batch_id = r.expected_batch_id
               JOIN import_batches AS t ON t.batch_id = r.reported_batch_id
               JOIN people AS p ON p.person_id = r.run_by
               ORDER BY r.run_at DESC, r.run_id DESC"""
        )
    ]


def build_capacity_report(
    connection: sqlite3.Connection, run_id: str, *, as_of: date | None = None
) -> dict[str, Any]:
    """Return metrics and evidence for one capacity reconciliation run."""
    run = connection.execute(
        """SELECT r.*, e.file_name AS expected_file, t.file_name AS reported_file,
                  e.row_count AS expected_row_count, t.row_count AS reported_row_count,
                  e.file_sha256 AS expected_sha256, t.file_sha256 AS reported_sha256,
                  e.imported_at AS expected_imported_at,
                  t.imported_at AS reported_imported_at
           FROM reconciliation_runs AS r
           JOIN import_batches AS e ON e.batch_id = r.expected_batch_id
           JOIN import_batches AS t ON t.batch_id = r.reported_batch_id
           WHERE r.run_id = ?""",
        (run_id,),
    ).fetchone()
    if run is None:
        raise ValidationError("Reconciliation run was not found.")
    rows = [
        dict(row)
        for row in connection.execute(
            """SELECT r.*, p.full_name AS employee_name, c.title AS case_title,
                      c.status AS case_status, c.owner_id, c.closed_at,
                      owner.full_name AS owner_name,
                      (SELECT COUNT(*) FROM tasks AS task
                       WHERE task.case_id = r.case_id AND task.status != 'COMPLETE')
                          AS open_task_count,
                      (SELECT MIN(task.due_date) FROM tasks AS task
                       WHERE task.case_id = r.case_id AND task.status != 'COMPLETE')
                          AS next_deadline,
                      (SELECT COUNT(*) FROM exceptions AS exception
                       WHERE exception.case_id = r.case_id AND exception.status = 'OPEN')
                          AS open_exception_count,
                      (SELECT COUNT(*) FROM case_notes AS note
                       WHERE note.case_id = r.case_id) AS note_count
               FROM capacity_reconciliations AS r
               JOIN people AS p ON p.person_id = r.employee_id
               LEFT JOIN cases AS c ON c.case_id = r.case_id
               LEFT JOIN people AS owner ON owner.person_id = c.owner_id
               WHERE r.run_id = ? ORDER BY r.employee_id, r.reporting_period""",
            (run_id,),
        )
    ]
    case_ids = [row["case_id"] for row in rows if row["case_id"]]
    placeholders = ", ".join("?" for _ in case_ids)
    notes = []
    exceptions = []
    audit_history = []
    if case_ids:
        notes = [dict(row) for row in connection.execute(f"""SELECT n.*, p.full_name AS author_name FROM case_notes AS n JOIN people AS p ON p.person_id = n.author_id WHERE n.case_id IN ({placeholders}) ORDER BY n.created_at""", case_ids)]
        exceptions = [dict(row) for row in connection.execute(f"SELECT * FROM exceptions WHERE case_id IN ({placeholders}) AND status = 'OPEN' ORDER BY due_date", case_ids)]
        audit_history = [dict(row) for row in connection.execute(f"SELECT * FROM audit_events WHERE case_id IN ({placeholders}) ORDER BY occurred_at DESC", case_ids)]
    reconciliation_ids = [row["reconciliation_id"] for row in rows]
    corrections = []
    if reconciliation_ids:
        rec_placeholders = ", ".join("?" for _ in reconciliation_ids)
        corrections = [dict(row) for row in connection.execute(f"""SELECT x.*, p.full_name AS actor_name FROM capacity_corrections AS x JOIN people AS p ON p.person_id = x.actor_id WHERE x.reconciliation_id IN ({rec_placeholders}) ORDER BY x.created_at""", reconciliation_ids)]
    latest_corrections = {}
    for correction in corrections:
        latest_corrections[correction["reconciliation_id"]] = correction
    report_day = as_of or date.today()
    for row in rows:
        latest = latest_corrections.get(row["reconciliation_id"])
        row["correction_count"] = sum(
            item["reconciliation_id"] == row["reconciliation_id"]
            for item in corrections
        )
        row["latest_correction_id"] = latest["correction_id"] if latest else None
        row["latest_resolution_type"] = latest.get("resolution_type") if latest else None
        row["corrected_hours"] = latest["corrected_hours"] if latest else None
        row["recovered_hours"] = latest["recovered_hours"] if latest else 0.0
        deadline = (
            date.fromisoformat(row["next_deadline"])
            if row["next_deadline"]
            else None
        )
        row["days_overdue"] = max((report_day - deadline).days, 0) if deadline else 0
        if row["case_status"] == "CLOSED":
            row["control_state"] = "CLOSED"
            row["next_action"] = "No action — case closed"
        elif latest:
            row["control_state"] = "CORRECTED"
            row["next_action"] = "Review closure readiness"
        elif deadline and deadline < report_day:
            row["control_state"] = "OVERDUE"
            row["next_action"] = "Investigate overdue correction"
        elif int(row["note_count"] or 0) > 0:
            row["control_state"] = "UNDER_INVESTIGATION"
            row["next_action"] = "Confirm correction evidence"
        elif row["discrepancy_type"] == "COMPLIANT":
            row["control_state"] = "COMPLIANT"
            row["next_action"] = "No action"
        else:
            row["control_state"] = "NEEDS_REVIEW"
            row["next_action"] = "Begin investigation"
    corrected_count = len(latest_corrections)
    discrepancies = [row for row in rows if row["discrepancy_type"] != "COMPLIANT"]
    metrics = {
        "total_records": len(rows),
        "compliant_records": sum(row["discrepancy_type"] == "COMPLIANT" for row in rows),
        "discrepancies": len(discrepancies),
        "compliance_rate": sum(row["discrepancy_type"] == "COMPLIANT" for row in rows) / len(rows) if rows else None,
        "missing": sum(row["discrepancy_type"] == "MISSING_TIMECARD" for row in rows),
        "duplicates": sum(row["discrepancy_type"] in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED"} for row in rows),
        "underreported": sum(row["discrepancy_type"] == "UNDERREPORTED" for row in rows),
        "overreported": sum(row["discrepancy_type"] == "OVERREPORTED" for row in rows),
        "unmatched": sum(row["discrepancy_type"] == "UNMATCHED_REPORTED" for row in rows),
        "expected_hours": sum(float(row["expected_hours"]) for row in rows if row["expected_hours"] is not None and row["discrepancy_type"] not in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED"}),
        "reported_hours": sum(float(row["reported_hours"]) for row in rows if row["reported_hours"] is not None and row["discrepancy_type"] not in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED"}),
        "net_variance_hours": sum(float(row["variance_hours"]) for row in rows if row["variance_hours"] is not None and row["discrepancy_type"] not in {"DUPLICATE_EXPECTED", "DUPLICATE_REPORTED"}),
        "fictional_billing_at_risk": sum(float(row["fictional_billing_at_risk"]) for row in rows),
        "fictional_overbilling_exposure": sum(float(row["fictional_overbilling_exposure"]) for row in rows),
        "corrected_discrepancies": corrected_count,
        "correction_rate": corrected_count / len(discrepancies) if discrepancies else None,
        "recovered_hours": sum(float(item["recovered_hours"]) for item in latest_corrections.values()),
        "open_discrepancy_cases": sum(
            row["case_id"] is not None and row["case_status"] != "CLOSED"
            for row in discrepancies
        ),
        "high_priority_findings": sum(
            row["case_status"] != "CLOSED" and row["severity"] == "HIGH"
            for row in discrepancies
        ),
        "overdue_corrections": sum(
            row["case_status"] != "CLOSED" and row["days_overdue"] > 0
            for row in discrepancies
        ),
        "under_investigation": sum(
            row["control_state"] == "UNDER_INVESTIGATION" for row in discrepancies
        ),
        "ready_for_closure_review": sum(
            row["control_state"] == "CORRECTED" for row in discrepancies
        ),
        "closed_discrepancies": sum(
            row["control_state"] == "CLOSED" for row in discrepancies
        ),
    }
    return {
        "run": dict(run),
        "metrics": metrics,
        "reconciliations": rows,
        "discrepancy_cases": discrepancies,
        "open_exceptions": exceptions,
        "investigation_notes": notes,
        "corrections": corrections,
        "audit_history": audit_history,
        "as_of": report_day.isoformat(),
    }
