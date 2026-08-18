from opsguard.database import table_count
from opsguard.synthetic_data import FICTIONAL_NOTICE, seed_synthetic_data


def test_seed_creates_expected_fictional_records(populated_database):
    assert table_count(populated_database, "people") == 48
    assert table_count(populated_database, "cases") == 40
    assert table_count(populated_database, "lifecycle_events") == 40
    assert table_count(populated_database, "lifecycle_items") == 160
    assert table_count(populated_database, "audit_events") == 40

    non_fictional = populated_database.execute(
        "SELECT COUNT(*) FROM people WHERE is_fictional != 1"
    ).fetchone()[0]
    assert non_fictional == 0
    assert "fictional" in FICTIONAL_NOTICE.lower()


def test_seed_is_repeatable_without_duplicates(populated_database):
    inserted = seed_synthetic_data(populated_database)

    assert inserted == 0
    assert table_count(populated_database, "cases") == 40
    assert table_count(populated_database, "lifecycle_items") == 160
    assert table_count(populated_database, "audit_events") == 40


def test_sample_data_uses_reserved_example_domain(populated_database):
    emails = populated_database.execute("SELECT email FROM people").fetchall()
    assert emails
    assert all(row["email"].endswith("@example.test") for row in emails)


def test_sample_records_do_not_name_real_companies(populated_database):
    text_fields = populated_database.execute(
        "SELECT full_name || ' ' || email AS text FROM people"
    ).fetchall()
    forbidden_names = ("ibm", "jpmorgan")
    combined_text = " ".join(row["text"].lower() for row in text_fields)
    assert all(name not in combined_text for name in forbidden_names)
