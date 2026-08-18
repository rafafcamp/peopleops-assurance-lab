from io import BytesIO

import pandas as pd
import pytest

from opsguard.import_service import ImportValidationError, import_file, validate_import


EXPECTED_CSV = b"""employee_id,reporting_period,expected_hours,fictional_hourly_rate
EMP-001,2026-08-10,40,100
EMP-002,2026-08-10,35.5,125
"""


def test_valid_csv_is_stored_with_hash_and_audit(populated_database):
    batch_id = import_file(
        populated_database,
        data_type="EXPECTED_CAPACITY",
        file_name="fictional-expected.csv",
        content=EXPECTED_CSV,
        synthetic_confirmed=True,
        actor_id="OPS-001",
    )

    batch = populated_database.execute(
        "SELECT * FROM import_batches WHERE batch_id = ?", (batch_id,)
    ).fetchone()
    assert batch["row_count"] == 2
    assert len(batch["file_sha256"]) == 64
    assert populated_database.execute(
        "SELECT COUNT(*) FROM expected_capacity WHERE batch_id = ?", (batch_id,)
    ).fetchone()[0] == 2
    assert populated_database.execute(
        "SELECT COUNT(*) FROM audit_events WHERE entity_id = ? AND action = 'SYNTHETIC_FILE_IMPORTED'",
        (batch_id,),
    ).fetchone()[0] == 1


def test_valid_xlsx_is_accepted(populated_database):
    frame = pd.DataFrame(
        [{"employee_id": "EMP-001", "reporting_period": "2026-08-10", "reported_hours": 40}]
    )
    content = BytesIO()
    frame.to_excel(content, index=False)

    rows = validate_import(
        populated_database,
        data_type="REPORTED_TIMECARD",
        file_name="fictional.xlsx",
        content=content.getvalue(),
        synthetic_confirmed=True,
    )
    assert rows[0]["reported_hours"] == 40


@pytest.mark.parametrize(
    "content, expected_message",
    [
        (b"employee_id,reporting_period,expected_hours\nEMP-001,2026-08-10,40\n", "Missing required columns"),
        (b"employee_id,reporting_period,expected_hours,fictional_hourly_rate\nEMP-001,2026-08-11,40,100\n", "must be a Monday"),
        (b"employee_id,reporting_period,expected_hours,fictional_hourly_rate\nREAL-001,2026-08-10,40,100\n", "not a fictional employee"),
        (b"employee_id,reporting_period,expected_hours,fictional_hourly_rate\nEMP-001,2026-08-10,200,100\n", "between 0 and 168"),
    ],
)
def test_invalid_rows_block_entire_import(populated_database, content, expected_message):
    with pytest.raises(ImportValidationError) as error:
        import_file(
            populated_database,
            data_type="EXPECTED_CAPACITY",
            file_name="bad.csv",
            content=content,
            synthetic_confirmed=True,
            actor_id="OPS-001",
        )
    assert expected_message in str(error.value)
    assert populated_database.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 0


def test_synthetic_confirmation_is_required(populated_database):
    with pytest.raises(ImportValidationError, match="synthetic data only"):
        validate_import(
            populated_database,
            data_type="EXPECTED_CAPACITY",
            file_name="expected.csv",
            content=EXPECTED_CSV,
            synthetic_confirmed=False,
        )


def test_duplicate_keys_are_importable_findings(populated_database):
    duplicate = EXPECTED_CSV + b"EMP-001,2026-08-10,40,100\n"
    rows = validate_import(
        populated_database,
        data_type="EXPECTED_CAPACITY",
        file_name="duplicates.csv",
        content=duplicate,
        synthetic_confirmed=True,
    )
    assert len(rows) == 3
