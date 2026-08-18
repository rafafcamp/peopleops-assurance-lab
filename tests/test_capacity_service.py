from datetime import date
from pathlib import Path

import pytest

from opsguard.capacity_service import (
    add_case_note,
    build_capacity_report,
    classify_reconciliation,
    correction_deadline,
    discrepancy_severity,
    record_correction,
    repair_capacity_case_ownership,
    recovered_hours,
    run_reconciliation,
)
from opsguard.case_service import (
    ValidationError,
    change_case_status,
    create_case,
    get_case_closure_readiness,
)
from opsguard.import_service import import_file


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _import_samples(connection):
    expected = import_file(
        connection,
        data_type="EXPECTED_CAPACITY",
        file_name="capacity_expected_demo.csv",
        content=(PROJECT_ROOT / "sample_data" / "capacity_expected_demo.csv").read_bytes(),
        synthetic_confirmed=True,
        actor_id="OPS-001",
    )
    reported = import_file(
        connection,
        data_type="REPORTED_TIMECARD",
        file_name="timecards_reported_demo.csv",
        content=(PROJECT_ROOT / "sample_data" / "timecards_reported_demo.csv").read_bytes(),
        synthetic_confirmed=True,
        actor_id="OPS-001",
    )
    return expected, reported


@pytest.mark.parametrize(
    "expected_count, reported_count, expected_hours, reported_hours, result",
    [
        (2, 2, None, None, "DUPLICATE_EXPECTED"),
        (1, 2, 40, None, "DUPLICATE_REPORTED"),
        (1, 0, 40, None, "MISSING_TIMECARD"),
        (0, 1, None, 40, "UNMATCHED_REPORTED"),
        (1, 1, 40, 35, "UNDERREPORTED"),
        (1, 1, 40, 45, "OVERREPORTED"),
        (1, 1, 40, 40, "COMPLIANT"),
    ],
)
def test_discrepancy_priority(expected_count, reported_count, expected_hours, reported_hours, result):
    assert classify_reconciliation(
        expected_count=expected_count,
        reported_count=reported_count,
        expected_hours=expected_hours,
        reported_hours=reported_hours,
    ) == result


def test_severity_and_deadline_rules():
    assert discrepancy_severity("MISSING_TIMECARD", None) == "HIGH"
    assert discrepancy_severity("UNDERREPORTED", -4) == "LOW"
    assert discrepancy_severity("UNDERREPORTED", -8) == "MEDIUM"
    assert discrepancy_severity("OVERREPORTED", 8.01) == "HIGH"
    assert discrepancy_severity("COMPLIANT", 0) is None
    assert correction_deadline(date(2026, 8, 12), "HIGH") == date(2026, 8, 14)
    assert correction_deadline(date(2026, 8, 12), "MEDIUM") == date(2026, 8, 15)
    assert correction_deadline(date(2026, 8, 12), "LOW") == date(2026, 8, 17)


def test_recovered_hours_formula_caps_overcorrection():
    assert recovered_hours(expected_hours=40, original_reported_hours=35, corrected_hours=38) == 3
    assert recovered_hours(expected_hours=40, original_reported_hours=35, corrected_hours=50) == 5
    assert recovered_hours(expected_hours=None, original_reported_hours=20, corrected_hours=30) == 0


def test_sample_reconciliation_creates_generic_cases_and_metrics(populated_database):
    expected, reported = _import_samples(populated_database)
    run_id = run_reconciliation(
        populated_database,
        expected_batch_id=expected,
        reported_batch_id=reported,
        owner_id="OPS-001",
        actor_id="OPS-001",
        run_date=date(2026, 8, 12),
    )
    report = build_capacity_report(
        populated_database, run_id, as_of=date(2026, 8, 12)
    )

    assert report["metrics"]["total_records"] == 7
    assert report["metrics"]["compliant_records"] == 1
    assert report["metrics"]["discrepancies"] == 6
    assert report["metrics"]["fictional_billing_at_risk"] == 4100
    assert report["metrics"]["fictional_overbilling_exposure"] == 600
    assert report["metrics"]["open_discrepancy_cases"] == 6
    assert report["metrics"]["high_priority_findings"] == 4
    assert report["metrics"]["overdue_corrections"] == 0
    assert len(report["discrepancy_cases"]) == 6
    assert populated_database.execute(
        "SELECT COUNT(*) FROM cases WHERE case_type = 'CAPACITY_COMPLIANCE'"
    ).fetchone()[0] == 6
    assert populated_database.execute(
        """SELECT COUNT(*) FROM tasks AS t JOIN cases AS c ON c.case_id = t.case_id
           WHERE c.case_type = 'CAPACITY_COMPLIANCE'"""
    ).fetchone()[0] == 6
    assert populated_database.execute(
        """SELECT COUNT(*) FROM exceptions AS x JOIN cases AS c ON c.case_id = x.case_id
           WHERE c.case_type = 'CAPACITY_COMPLIANCE'"""
    ).fetchone()[0] == 6

    duplicate_rows = [row for row in report["reconciliations"] if row["discrepancy_type"].startswith("DUPLICATE")]
    assert all(row["fictional_billing_at_risk"] == 0 for row in duplicate_rows)
    assert all(row["fictional_overbilling_exposure"] == 0 for row in duplicate_rows)

    with pytest.raises(ValidationError, match="already been reconciled"):
        run_reconciliation(
            populated_database,
            expected_batch_id=expected,
            reported_batch_id=reported,
            owner_id="OPS-001",
            actor_id="OPS-001",
        )


def test_notes_corrections_and_audit_history(populated_database):
    expected, reported = _import_samples(populated_database)
    run_id = run_reconciliation(
        populated_database,
        expected_batch_id=expected,
        reported_batch_id=reported,
        owner_id="OPS-001",
        actor_id="OPS-001",
        run_date=date(2026, 8, 12),
    )
    underreported = populated_database.execute(
        "SELECT * FROM capacity_reconciliations WHERE run_id = ? AND discrepancy_type = 'UNDERREPORTED'",
        (run_id,),
    ).fetchone()
    note_id = add_case_note(
        populated_database,
        case_id=underreported["case_id"],
        note="Reviewed the synthetic weekly timecard.",
        actor_id="OPS-001",
    )
    correction_id = record_correction(
        populated_database,
        reconciliation_id=underreported["reconciliation_id"],
        corrected_hours=40,
        evidence="Synthetic corrected timecard approved by fictional manager.",
        actor_id="OPS-001",
    )
    report = build_capacity_report(
        populated_database, run_id, as_of=date(2026, 8, 12)
    )

    assert report["metrics"]["recovered_hours"] == 5
    assert report["metrics"]["corrected_discrepancies"] == 1
    assert report["metrics"]["correction_rate"] == pytest.approx(1 / 6)
    assert report["investigation_notes"][0]["note_id"] == note_id
    assert report["corrections"][0]["correction_id"] == correction_id
    corrected_record = next(
        row
        for row in report["discrepancy_cases"]
        if row["reconciliation_id"] == underreported["reconciliation_id"]
    )
    assert corrected_record["control_state"] == "CORRECTED"
    assert corrected_record["next_action"] == "Review closure readiness"
    assert corrected_record["open_task_count"] == 0
    assert corrected_record["open_exception_count"] == 0
    actions = {
        row[0]
        for row in populated_database.execute(
            "SELECT action FROM audit_events WHERE case_id = ?", (underreported["case_id"],)
        )
    }
    assert "INVESTIGATION_NOTE_ADDED" in actions
    assert "CAPACITY_CORRECTION_RECORDED" in actions
    assert populated_database.execute(
        "SELECT status FROM tasks WHERE case_id = ?", (underreported["case_id"],)
    ).fetchone()[0] == "COMPLETE"
    assert populated_database.execute(
        "SELECT status FROM exceptions WHERE case_id = ?", (underreported["case_id"],)
    ).fetchone()[0] == "RESOLVED"
    assert get_case_closure_readiness(
        populated_database, case_id=underreported["case_id"]
    )["eligible"]


def test_capacity_case_requires_reconciliation_and_correction(populated_database):
    with pytest.raises(ValidationError, match="must be created by reconciling"):
        create_case(
            populated_database,
            case_type="CAPACITY_COMPLIANCE",
            title="Disconnected case",
            subject_person_id="EMP-001",
            risk_level="HIGH",
            owner_id="OPS-001",
            effective_date=date(2026, 8, 10),
            actor_id="OPS-001",
        )

    expected, reported = _import_samples(populated_database)
    run_id = run_reconciliation(
        populated_database,
        expected_batch_id=expected,
        reported_batch_id=reported,
        owner_id="OPS-001",
        actor_id="OPS-001",
        run_date=date(2026, 8, 12),
    )
    row = populated_database.execute(
        "SELECT * FROM capacity_reconciliations WHERE run_id = ? AND discrepancy_type = 'UNDERREPORTED'",
        (run_id,),
    ).fetchone()
    readiness = get_case_closure_readiness(
        populated_database, case_id=row["case_id"]
    )
    assert not readiness["eligible"]
    assert any(
        blocker["area"] == "Workforce compliance evidence"
        for blocker in readiness["blockers"]
    )
    with pytest.raises(ValidationError, match="Corrected hours must match expected"):
        record_correction(
            populated_database,
            reconciliation_id=row["reconciliation_id"],
            corrected_hours=39,
            evidence="Synthetic evidence.",
            actor_id="OPS-001",
        )


def test_closed_capacity_case_rejects_late_correction(populated_database):
    expected, reported = _import_samples(populated_database)
    run_id = run_reconciliation(
        populated_database,
        expected_batch_id=expected,
        reported_batch_id=reported,
        owner_id="OPS-001",
        actor_id="OPS-001",
        run_date=date(2026, 8, 12),
    )
    row = populated_database.execute(
        "SELECT * FROM capacity_reconciliations WHERE run_id = ? AND discrepancy_type = 'UNDERREPORTED'",
        (run_id,),
    ).fetchone()
    record_correction(
        populated_database,
        reconciliation_id=row["reconciliation_id"],
        corrected_hours=40,
        evidence="Synthetic correction confirmed.",
        actor_id="OPS-001",
    )
    change_case_status(
        populated_database,
        case_id=row["case_id"],
        new_status="CLOSED",
        actor_id="OPS-001",
    )
    with pytest.raises(ValidationError, match="closed case"):
        record_correction(
            populated_database,
            reconciliation_id=row["reconciliation_id"],
            corrected_hours=40,
            evidence="Late synthetic evidence.",
            actor_id="OPS-001",
        )


def test_reconciliation_rolls_back_everything_on_control_failure(
    populated_database, monkeypatch
):
    expected, reported = _import_samples(populated_database)

    def fail_exception(*args, **kwargs):
        raise RuntimeError("simulated control failure")

    monkeypatch.setattr("opsguard.capacity_service.add_exception", fail_exception)
    with pytest.raises(RuntimeError, match="simulated"):
        run_reconciliation(
            populated_database,
            expected_batch_id=expected,
            reported_batch_id=reported,
            owner_id="OPS-001",
            actor_id="OPS-001",
            run_date=date(2026, 8, 12),
        )
    assert populated_database.execute("SELECT COUNT(*) FROM reconciliation_runs").fetchone()[0] == 0
    assert populated_database.execute(
        "SELECT COUNT(*) FROM cases WHERE case_type = 'CAPACITY_COMPLIANCE'"
    ).fetchone()[0] == 0
    assert populated_database.execute("SELECT COUNT(*) FROM capacity_reconciliations").fetchone()[0] == 0


def test_legacy_manager_ownership_is_repaired_with_audit(populated_database):
    expected, reported = _import_samples(populated_database)
    run_id = run_reconciliation(
        populated_database,
        expected_batch_id=expected,
        reported_batch_id=reported,
        owner_id="OPS-001",
        actor_id="OPS-001",
        run_date=date(2026, 8, 12),
    )
    case_id = populated_database.execute(
        "SELECT case_id FROM capacity_reconciliations WHERE run_id = ? AND case_id IS NOT NULL LIMIT 1",
        (run_id,),
    ).fetchone()[0]
    with populated_database:
        populated_database.execute(
            "UPDATE cases SET owner_id = 'MGR-001' WHERE case_id = ?", (case_id,)
        )
        populated_database.execute(
            "UPDATE tasks SET owner_id = 'MGR-001' WHERE case_id = ?", (case_id,)
        )
        populated_database.execute(
            "UPDATE exceptions SET owner_id = 'MGR-001' WHERE case_id = ?", (case_id,)
        )
    assert repair_capacity_case_ownership(populated_database) == [case_id]
    assert populated_database.execute(
        "SELECT owner_id FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == "OPS-001"
    assert populated_database.execute(
        "SELECT COUNT(*) FROM audit_events WHERE case_id = ? AND action = 'CAPACITY_OWNERSHIP_REPAIRED'",
        (case_id,),
    ).fetchone()[0] == 1
