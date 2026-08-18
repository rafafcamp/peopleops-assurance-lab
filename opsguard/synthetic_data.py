"""Generate deterministic fictional records for demonstrations and tests."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

from opsguard.audit_service import record_audit_event


FICTIONAL_NOTICE = "All people and operational records shown here are fictional."
REFERENCE_DATE = date(2026, 8, 11)

FIRST_NAMES = (
    "Avery", "Blake", "Casey", "Drew", "Emery", "Finley", "Harper", "Jamie",
    "Kai", "Logan", "Morgan", "Noel", "Parker", "Quinn", "Reese", "Rowan",
    "Sage", "Taylor", "Winter", "Zion",
)
LAST_NAMES = ("Brooks", "Chen", "Diaz", "Evans", "Foster", "Gupta", "Hughes", "Ito")
FICTIONAL_TEAMS = ("Operations", "Compliance", "Finance", "Technology")
FICTIONAL_LOCATIONS = ("New York", "London", "São Paulo", "Singapore")


def _timestamp() -> str:
    return datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc).isoformat()


def seed_synthetic_data(connection: sqlite3.Connection, case_count: int = 40) -> int:
    """Insert a repeatable fictional dataset once and return new case count."""
    existing = connection.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    if existing:
        return 0

    created_at = _timestamp()
    managers = [
        (f"MGR-{number:03d}", f"M{number:03d}", f"Fictional Manager {number}",
         f"manager{number}@example.test", "MANAGER", None, 1, created_at,
         FICTIONAL_TEAMS[(number - 1) % 4], FICTIONAL_LOCATIONS[(number - 1) % 4])
        for number in range(1, 6)
    ]
    owners = [
        (f"OPS-{number:03d}", f"O{number:03d}", f"Fictional Operations Owner {number}",
         f"owner{number}@example.test", "OPERATIONS", None, 1, created_at,
         "Operations", FICTIONAL_LOCATIONS[(number - 1) % 4])
        for number in range(1, 4)
    ]
    connection.executemany(
        """INSERT INTO people
        (person_id, employee_code, full_name, email, role, manager_id, is_fictional,
         created_at, team, location)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        managers + owners,
    )

    people = []
    cases = []
    events = []
    for index in range(1, case_count + 1):
        person_id = f"EMP-{index:03d}"
        manager_id = f"MGR-{((index - 1) % 5) + 1:03d}"
        owner_id = f"OPS-{((index - 1) % 3) + 1:03d}"
        full_name = f"{FIRST_NAMES[(index - 1) % len(FIRST_NAMES)]} {LAST_NAMES[(index - 1) % len(LAST_NAMES)]}"
        people.append(
            (
                person_id,
                f"E{index:04d}",
                full_name,
                f"employee{index:03d}@example.test",
                "EMPLOYEE",
                manager_id,
                1,
                created_at,
                FICTIONAL_TEAMS[(index - 1) % len(FICTIONAL_TEAMS)],
                FICTIONAL_LOCATIONS[(index - 1) % len(FICTIONAL_LOCATIONS)],
            )
        )

        event_type = "ONBOARDING" if index <= case_count // 2 else "OFFBOARDING"
        effective_date = REFERENCE_DATE + timedelta(days=(index % 21) - 10)
        status = ("OPEN", "IN_PROGRESS", "CLOSED")[index % 3]
        risk = ("LOW", "MEDIUM", "HIGH", "CRITICAL")[index % 4]
        case_id = f"CASE-{index:04d}"
        cases.append(
            (
                case_id,
                "EMPLOYEE_LIFECYCLE",
                f"{event_type.title()} control review — {full_name}",
                person_id,
                status,
                risk,
                owner_id,
                effective_date.isoformat(),
                created_at,
            )
        )

        approved = "APPROVED" if index % 5 else "PENDING"
        complete = "COMPLETE" if index % 4 else "PENDING"
        market_data = "NOT_REQUIRED" if index % 3 else complete
        events.append(
            (
                f"EVENT-{index:04d}",
                case_id,
                event_type,
                approved,
                complete,
                complete,
                complete,
                market_data,
                float(50 + (index % 8) * 25),
                effective_date.isoformat(),
            )
        )

    connection.executemany(
        """INSERT INTO people
        (person_id, employee_code, full_name, email, role, manager_id, is_fictional,
         created_at, team, location)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        people,
    )
    connection.executemany(
        """INSERT INTO cases
        (case_id, case_type, title, subject_person_id, status, risk_level, owner_id,
         effective_date, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        cases,
    )
    connection.executemany(
        """INSERT INTO lifecycle_events
        (event_id, case_id, event_type, manager_approval_status, hardware_status,
         application_access_status, building_access_status, market_data_status,
         monthly_cost, due_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        events,
    )
    for case in cases:
        case_id = case[0]
        record_audit_event(
            connection,
            case_id=case_id,
            entity_type="CASE",
            entity_id=case_id,
            action="SYNTHETIC_CASE_SEEDED",
            actor_id="SYSTEM",
            details={"source": "Phase 1 synthetic dataset"},
            occurred_at=created_at,
        )
    connection.commit()
    return case_count
