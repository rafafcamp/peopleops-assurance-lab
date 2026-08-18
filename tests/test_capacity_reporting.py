from datetime import date
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from opsguard.capacity_reporting import build_capacity_workbook
from opsguard.capacity_service import build_capacity_report, run_reconciliation
from opsguard.import_service import import_file


PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_SHEETS = [
    "Capacity Summary",
    "Reconciliation Details",
    "Discrepancy Cases",
    "Open Exceptions",
    "Investigation Notes",
    "Corrections and Recovery",
    "Import Validation",
    "Metric Definitions",
]


def test_capacity_workbook_structure_and_summary(populated_database):
    expected = import_file(
        populated_database,
        data_type="EXPECTED_CAPACITY",
        file_name="expected.csv",
        content=(PROJECT_ROOT / "sample_data" / "capacity_expected_demo.csv").read_bytes(),
        synthetic_confirmed=True,
        actor_id="OPS-001",
    )
    reported = import_file(
        populated_database,
        data_type="REPORTED_TIMECARD",
        file_name="reported.csv",
        content=(PROJECT_ROOT / "sample_data" / "timecards_reported_demo.csv").read_bytes(),
        synthetic_confirmed=True,
        actor_id="OPS-001",
    )
    run_id = run_reconciliation(
        populated_database,
        expected_batch_id=expected,
        reported_batch_id=reported,
        owner_id="OPS-001",
        actor_id="OPS-001",
        run_date=date(2026, 8, 12),
    )
    report = build_capacity_report(populated_database, run_id)
    workbook = load_workbook(BytesIO(build_capacity_workbook(report)), data_only=True)

    assert workbook.sheetnames == EXPECTED_SHEETS
    assert workbook["Capacity Summary"]["A1"].value == "PeopleOps Assurance Lab capacity compliance summary"
    assert workbook["Reconciliation Details"].freeze_panes == "A5"
    assert workbook["Reconciliation Details"].tables
    assert "Workflow" in [
        cell.value for cell in workbook["Reconciliation Details"][4]
    ]
    assert "Workflow" in [cell.value for cell in workbook["Discrepancy Cases"][4]]
    values = {
        workbook["Capacity Summary"].cell(row, 1).value: workbook["Capacity Summary"].cell(row, 2).value
        for row in range(5, 22)
    }
    assert values["Discrepancies"] == report["metrics"]["discrepancies"]
    assert values["Fictional billing at risk"] == report["metrics"]["fictional_billing_at_risk"]
