import sqlite3

import pytest

from opsguard.audit_service import list_audit_events


def test_seeded_cases_have_audit_history(populated_database):
    events = list_audit_events(populated_database, case_id="CASE-0001")

    assert len(events) == 1
    assert events[0]["action"] == "SYNTHETIC_CASE_SEEDED"
    assert events[0]["actor_id"] == "SYSTEM"


def test_audit_event_cannot_be_changed_or_deleted(populated_database):
    audit_id = populated_database.execute(
        "SELECT audit_id FROM audit_events LIMIT 1"
    ).fetchone()[0]

    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        populated_database.execute(
            "UPDATE audit_events SET action = 'HIDDEN_CHANGE' WHERE audit_id = ?",
            (audit_id,),
        )
    populated_database.rollback()

    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        populated_database.execute(
            "DELETE FROM audit_events WHERE audit_id = ?", (audit_id,)
        )

