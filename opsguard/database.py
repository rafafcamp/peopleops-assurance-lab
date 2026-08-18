"""SQLite setup and read helpers for PeopleOps Assurance Lab."""

from __future__ import annotations

import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "data" / "opsguard.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    person_id TEXT PRIMARY KEY,
    employee_code TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,
    manager_id TEXT,
    is_fictional INTEGER NOT NULL DEFAULT 1 CHECK (is_fictional = 1),
    created_at TEXT NOT NULL,
    team TEXT,
    location TEXT,
    FOREIGN KEY (manager_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    case_type TEXT NOT NULL,
    title TEXT NOT NULL,
    subject_person_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')),
    risk_level TEXT NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    owner_id TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    closed_at TEXT,
    FOREIGN KEY (subject_person_id) REFERENCES people(person_id),
    FOREIGN KEY (owner_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS lifecycle_events (
    event_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL CHECK (event_type IN ('ONBOARDING', 'OFFBOARDING')),
    manager_approval_status TEXT NOT NULL,
    hardware_status TEXT NOT NULL,
    application_access_status TEXT NOT NULL,
    building_access_status TEXT NOT NULL,
    market_data_status TEXT NOT NULL,
    monthly_cost REAL NOT NULL CHECK (monthly_cost >= 0),
    due_date TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id)
);

CREATE TABLE IF NOT EXISTS lifecycle_items (
    item_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    item_type TEXT NOT NULL CHECK (
        item_type IN ('HARDWARE', 'APPLICATION_ACCESS', 'BUILDING_ACCESS', 'MARKET_DATA')
    ),
    item_name TEXT NOT NULL,
    is_required INTEGER NOT NULL CHECK (is_required IN (0, 1)),
    requires_approval INTEGER NOT NULL CHECK (requires_approval IN (0, 1)),
    approval_status TEXT NOT NULL CHECK (
        approval_status IN ('NOT_REQUIRED', 'PENDING', 'APPROVED', 'REJECTED')
    ),
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'COMPLETE', 'NOT_REQUIRED')),
    due_date TEXT NOT NULL,
    completed_at TEXT,
    one_time_cost REAL NOT NULL DEFAULT 0 CHECK (one_time_cost >= 0),
    monthly_cost REAL NOT NULL DEFAULT 0 CHECK (monthly_cost >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (event_id) REFERENCES lifecycle_events(event_id),
    FOREIGN KEY (case_id) REFERENCES cases(case_id)
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    title TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'IN_PROGRESS', 'COMPLETE')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (case_id) REFERENCES cases(case_id),
    FOREIGN KEY (owner_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    approver_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('PENDING', 'APPROVED', 'REJECTED')),
    comments TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (case_id) REFERENCES cases(case_id),
    FOREIGN KEY (approver_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS exceptions (
    exception_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'RESOLVED')),
    owner_id TEXT NOT NULL,
    due_date TEXT NOT NULL,
    resolution_note TEXT NOT NULL DEFAULT '',
    resolved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id),
    FOREIGN KEY (owner_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS audit_events (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    details TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id)
);

CREATE TABLE IF NOT EXISTS import_batches (
    batch_id TEXT PRIMARY KEY,
    data_type TEXT NOT NULL CHECK (data_type IN ('EXPECTED_CAPACITY', 'REPORTED_TIMECARD')),
    file_name TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    imported_by TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL CHECK (is_synthetic = 1),
    FOREIGN KEY (imported_by) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS expected_capacity (
    expected_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    reporting_period TEXT NOT NULL,
    expected_hours REAL NOT NULL CHECK (expected_hours >= 0 AND expected_hours <= 168),
    fictional_hourly_rate REAL NOT NULL CHECK (fictional_hourly_rate >= 0),
    source_row INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (batch_id) REFERENCES import_batches(batch_id),
    FOREIGN KEY (employee_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS reported_timecards (
    reported_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    reporting_period TEXT NOT NULL,
    reported_hours REAL NOT NULL CHECK (reported_hours >= 0 AND reported_hours <= 168),
    source_row INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (batch_id) REFERENCES import_batches(batch_id),
    FOREIGN KEY (employee_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS reconciliation_runs (
    run_id TEXT PRIMARY KEY,
    expected_batch_id TEXT NOT NULL,
    reported_batch_id TEXT NOT NULL,
    run_by TEXT NOT NULL,
    run_at TEXT NOT NULL,
    FOREIGN KEY (expected_batch_id) REFERENCES import_batches(batch_id),
    FOREIGN KEY (reported_batch_id) REFERENCES import_batches(batch_id),
    FOREIGN KEY (run_by) REFERENCES people(person_id),
    UNIQUE (expected_batch_id, reported_batch_id)
);

CREATE TABLE IF NOT EXISTS capacity_reconciliations (
    reconciliation_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    reporting_period TEXT NOT NULL,
    expected_record_count INTEGER NOT NULL,
    reported_record_count INTEGER NOT NULL,
    expected_hours REAL,
    reported_hours REAL,
    variance_hours REAL,
    discrepancy_type TEXT NOT NULL CHECK (discrepancy_type IN (
        'DUPLICATE_EXPECTED', 'DUPLICATE_REPORTED', 'MISSING_TIMECARD',
        'UNMATCHED_REPORTED', 'UNDERREPORTED', 'OVERREPORTED', 'COMPLIANT'
    )),
    severity TEXT CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH')),
    fictional_hourly_rate REAL,
    fictional_billing_at_risk REAL NOT NULL DEFAULT 0,
    fictional_overbilling_exposure REAL NOT NULL DEFAULT 0,
    case_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES reconciliation_runs(run_id),
    FOREIGN KEY (employee_id) REFERENCES people(person_id),
    FOREIGN KEY (case_id) REFERENCES cases(case_id),
    UNIQUE (run_id, employee_id, reporting_period)
);

CREATE TABLE IF NOT EXISTS case_notes (
    note_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    note TEXT NOT NULL,
    author_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(case_id),
    FOREIGN KEY (author_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS capacity_corrections (
    correction_id TEXT PRIMARY KEY,
    reconciliation_id TEXT NOT NULL,
    corrected_hours REAL NOT NULL CHECK (corrected_hours >= 0 AND corrected_hours <= 168),
    resolution_type TEXT NOT NULL DEFAULT 'HOURS_CORRECTED',
    recovered_hours REAL NOT NULL CHECK (recovered_hours >= 0),
    evidence TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (reconciliation_id) REFERENCES capacity_reconciliations(reconciliation_id),
    FOREIGN KEY (actor_id) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS ai_requests (
    request_id TEXT PRIMARY KEY,
    request_text TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('COMPLETED', 'REFUSED', 'ERROR')),
    response_id TEXT,
    proposal_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (requested_by) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS ai_reviews (
    review_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    reviewer_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('ACCEPTED', 'EDITED', 'REJECTED')),
    review_note TEXT NOT NULL,
    applied_case_id TEXT,
    reviewed_at TEXT NOT NULL,
    FOREIGN KEY (request_id) REFERENCES ai_requests(request_id),
    FOREIGN KEY (reviewer_id) REFERENCES people(person_id),
    FOREIGN KEY (applied_case_id) REFERENCES cases(case_id)
);

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id TEXT PRIMARY KEY,
    request_text TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'COMPLETED', 'ERROR', 'STOPPED')),
    conclusion_json TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (requested_by) REFERENCES people(person_id)
);

CREATE TABLE IF NOT EXISTS agent_tool_calls (
    tool_call_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL CHECK (sequence_number > 0),
    tool_name TEXT NOT NULL,
    arguments_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('COMPLETED', 'CACHED', 'ERROR')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES agent_runs(run_id),
    UNIQUE (run_id, sequence_number)
);

CREATE TABLE IF NOT EXISTS agent_reviews (
    review_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL UNIQUE,
    reviewer_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('APPLIED', 'REJECTED')),
    review_note TEXT NOT NULL,
    approved_action_json TEXT,
    result_entity_type TEXT,
    result_entity_id TEXT,
    reviewed_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES agent_runs(run_id),
    FOREIGN KEY (reviewer_id) REFERENCES people(person_id)
);

CREATE INDEX IF NOT EXISTS idx_tasks_case_id ON tasks(case_id);
CREATE INDEX IF NOT EXISTS idx_lifecycle_items_case_id ON lifecycle_items(case_id);
CREATE INDEX IF NOT EXISTS idx_approvals_case_id ON approvals(case_id);
CREATE INDEX IF NOT EXISTS idx_exceptions_case_id ON exceptions(case_id);
CREATE INDEX IF NOT EXISTS idx_audit_case_id ON audit_events(case_id);
CREATE INDEX IF NOT EXISTS idx_expected_batch ON expected_capacity(batch_id);
CREATE INDEX IF NOT EXISTS idx_reported_batch ON reported_timecards(batch_id);
CREATE INDEX IF NOT EXISTS idx_capacity_run ON capacity_reconciliations(run_id);
CREATE INDEX IF NOT EXISTS idx_case_notes_case ON case_notes(case_id);
CREATE INDEX IF NOT EXISTS idx_capacity_corrections_reconciliation
    ON capacity_corrections(reconciliation_id);
CREATE INDEX IF NOT EXISTS idx_ai_requests_created_at ON ai_requests(created_at);
CREATE INDEX IF NOT EXISTS idx_ai_reviews_request ON ai_reviews(request_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_created_at ON agent_runs(created_at);
CREATE INDEX IF NOT EXISTS idx_agent_tool_calls_run ON agent_tool_calls(run_id);
CREATE INDEX IF NOT EXISTS idx_agent_reviews_run ON agent_reviews(run_id);

CREATE TRIGGER IF NOT EXISTS audit_events_no_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'Audit events are immutable');
END;

CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'Audit events are immutable');
END;
"""


def connect(database_path: Path | str = DEFAULT_DATABASE_PATH) -> sqlite3.Connection:
    """Open a database connection with relationship checks enabled."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database_path: Path | str = DEFAULT_DATABASE_PATH) -> None:
    """Create all approved tables and safely migrate existing Phase 1 data."""
    with connect(database_path) as connection:
        connection.executescript(SCHEMA)
        _ensure_column(connection, "exceptions", "source_rule", "TEXT")
        _ensure_column(connection, "exceptions", "source_entity_id", "TEXT")
        _ensure_column(
            connection, "exceptions", "escalation_level", "INTEGER NOT NULL DEFAULT 0"
        )
        _ensure_column(connection, "exceptions", "escalated_at", "TEXT")
        _ensure_column(connection, "people", "team", "TEXT")
        _ensure_column(connection, "people", "location", "TEXT")
        _ensure_column(connection, "cases", "closed_at", "TEXT")
        _ensure_column(connection, "tasks", "completed_at", "TEXT")
        _ensure_column(
            connection,
            "capacity_corrections",
            "resolution_type",
            "TEXT NOT NULL DEFAULT 'HOURS_CORRECTED'",
        )
        _backfill_fictional_reporting_dimensions(connection)
        connection.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS idx_exception_control_source
               ON exceptions(case_id, source_rule, source_entity_id)
               WHERE source_rule IS NOT NULL"""
        )
        connection.execute(
            """INSERT INTO audit_events
               (case_id, entity_type, entity_id, action, actor_id, details, occurred_at)
               SELECT c.case_id, 'CASE', c.case_id, 'SYNTHETIC_CASE_SEEDED', 'SYSTEM',
                      '{"source": "Phase 1 synthetic dataset"}', c.created_at
               FROM cases AS c
               WHERE NOT EXISTS (
                   SELECT 1 FROM audit_events AS a
                   WHERE a.entity_type = 'CASE' AND a.entity_id = c.case_id
               )"""
        )


def table_count(connection: sqlite3.Connection, table_name: str) -> int:
    """Return the number of rows in one known application table."""
    allowed_tables = {
        "people",
        "cases",
        "lifecycle_events",
        "lifecycle_items",
        "tasks",
        "approvals",
        "exceptions",
        "audit_events",
        "import_batches",
        "expected_capacity",
        "reported_timecards",
        "reconciliation_runs",
        "capacity_reconciliations",
        "case_notes",
        "capacity_corrections",
        "ai_requests",
        "ai_reviews",
        "agent_runs",
        "agent_tool_calls",
        "agent_reviews",
    }
    if table_name not in allowed_tables:
        raise ValueError(f"Unknown table: {table_name}")
    row = connection.execute(f"SELECT COUNT(*) AS total FROM {table_name}").fetchone()
    return int(row["total"])


def _ensure_column(
    connection: sqlite3.Connection, table_name: str, column_name: str, definition: str
) -> None:
    """Add one column when migrating an older local database."""
    allowed_tables = {
        "exceptions", "people", "cases", "tasks", "capacity_corrections"
    }
    allowed_columns = {
        "source_rule",
        "source_entity_id",
        "escalation_level",
        "escalated_at",
        "team",
        "location",
        "closed_at",
        "completed_at",
        "resolution_type",
    }
    if table_name not in allowed_tables or column_name not in allowed_columns:
        raise ValueError("Unsupported database migration")
    columns = {
        row["name"] for row in connection.execute(f"PRAGMA table_info({table_name})")
    }
    if column_name not in columns:
        connection.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
        )


def _backfill_fictional_reporting_dimensions(
    connection: sqlite3.Connection,
) -> None:
    """Populate stable fictional reporting dimensions without changing user-entered data."""
    teams = ("Operations", "Compliance", "Finance", "Technology")
    locations = ("New York", "London", "São Paulo", "Singapore")
    rows = connection.execute(
        "SELECT person_id, employee_code, team, location FROM people ORDER BY person_id"
    ).fetchall()
    for position, row in enumerate(rows):
        suffix = "".join(character for character in row["employee_code"] if character.isdigit())
        stable_number = int(suffix) if suffix else position + 1
        connection.execute(
            """UPDATE people
               SET team = COALESCE(team, ?), location = COALESCE(location, ?)
               WHERE person_id = ?""",
            (
                teams[(stable_number - 1) % len(teams)],
                locations[(stable_number - 1) % len(locations)],
                row["person_id"],
            ),
        )
