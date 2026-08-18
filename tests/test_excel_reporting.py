from io import BytesIO

from openpyxl import load_workbook

from opsguard.excel_reporting import build_management_workbook, workbook_sheet_names
from opsguard.reporting_service import build_management_report


EXPECTED_SHEETS = [
    "Executive Summary",
    "Case Details",
    "Open Exceptions",
    "Overdue Tasks",
    "Control Evidence",
    "Audit History",
    "Metric Definitions",
]


def test_management_workbook_has_required_professional_structure(populated_database):
    report = build_management_report(populated_database, as_of="2026-08-12")
    workbook_bytes = build_management_workbook(report)

    assert workbook_sheet_names(workbook_bytes) == EXPECTED_SHEETS
    workbook = load_workbook(BytesIO(workbook_bytes), data_only=False)
    assert workbook["Executive Summary"]["A1"].value == "PeopleOps Assurance Lab executive summary"
    assert "Synthetic data only" in workbook["Executive Summary"]["A2"].value
    assert workbook["Case Details"].freeze_panes == "A5"
    assert workbook["Case Details"].tables
    case_headers = [cell.value for cell in workbook["Case Details"][4]]
    audit_headers = [cell.value for cell in workbook["Audit History"][4]]
    assert "Workflow" in case_headers
    assert "Case type" in case_headers
    assert "Workflow" in audit_headers
    assert workbook["Metric Definitions"].max_row > 10


def test_workbook_summary_reconciles_to_report(populated_database):
    report = build_management_report(populated_database, as_of="2026-08-12")
    workbook = load_workbook(
        BytesIO(build_management_workbook(report)), read_only=True, data_only=True
    )
    summary = workbook["Executive Summary"]
    values = {summary.cell(row, 1).value: summary.cell(row, 2).value for row in range(5, 18)}

    assert values["Open cases"] == report["metrics"]["open_cases"]
    assert values["SLA compliance"] == report["metrics"]["sla_compliance"]
    assert values["Fictional monthly subscription exposure"] == report["metrics"]["fictional_monthly_cost"]
