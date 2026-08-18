from opsguard.database import connect, initialize_database, table_count


def test_database_initialization_is_safe_to_repeat(tmp_path):
    database_path = tmp_path / "repeatable.db"

    initialize_database(database_path)
    initialize_database(database_path)

    with connect(database_path) as connection:
        assert table_count(connection, "people") == 0
        assert table_count(connection, "cases") == 0
        assert table_count(connection, "lifecycle_events") == 0
        assert table_count(connection, "lifecycle_items") == 0
        assert table_count(connection, "tasks") == 0
        assert table_count(connection, "approvals") == 0
        assert table_count(connection, "exceptions") == 0
        assert table_count(connection, "audit_events") == 0
        assert table_count(connection, "import_batches") == 0
        assert table_count(connection, "expected_capacity") == 0
        assert table_count(connection, "reported_timecards") == 0
        assert table_count(connection, "reconciliation_runs") == 0
        assert table_count(connection, "capacity_reconciliations") == 0
        assert table_count(connection, "case_notes") == 0
        assert table_count(connection, "capacity_corrections") == 0
        assert table_count(connection, "ai_requests") == 0
        assert table_count(connection, "ai_reviews") == 0
        assert table_count(connection, "agent_runs") == 0
        assert table_count(connection, "agent_tool_calls") == 0
        assert table_count(connection, "agent_reviews") == 0
        assert {row["name"] for row in connection.execute("PRAGMA table_info(people)")} >= {
            "team",
            "location",
        }
        assert "closed_at" in {
            row["name"] for row in connection.execute("PRAGMA table_info(cases)")
        }
        assert "completed_at" in {
            row["name"] for row in connection.execute("PRAGMA table_info(tasks)")
        }


def test_reporting_dimensions_are_backfilled_without_overwriting(populated_database):
    first = populated_database.execute(
        "SELECT person_id, team, location FROM people ORDER BY person_id LIMIT 1"
    ).fetchone()
    assert first["team"]
    assert first["location"]

    populated_database.execute(
        "UPDATE people SET team = 'Custom fictional team' WHERE person_id = ?",
        (first["person_id"],),
    )
    from opsguard.database import _backfill_fictional_reporting_dimensions

    _backfill_fictional_reporting_dimensions(populated_database)
    preserved = populated_database.execute(
        "SELECT team FROM people WHERE person_id = ?", (first["person_id"],)
    ).fetchone()[0]
    assert preserved == "Custom fictional team"


def test_unknown_table_name_is_rejected(populated_database):
    try:
        table_count(populated_database, "not_a_real_table")
    except ValueError as error:
        assert "Unknown table" in str(error)
    else:
        raise AssertionError("Unknown table name should have been rejected")
