"""Excel reporting for synthetic capacity/timecard compliance."""

from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from opsguard.excel_reporting import NAVY, TEAL, WHITE, _add_table_sheet, _title_block
from opsguard.reporting_service import ReportFilters
from opsguard.workflow_labels import case_workflow_label


CAPACITY_METRIC_DEFINITIONS = [
    {"metric": "Compliance rate", "definition": "Records whose expected and reported hours match within 0.01 hours.", "formula": "Compliant reconciliation keys / all reconciliation keys."},
    {"metric": "Difference in hours", "definition": "Signed difference between reported and expected hours.", "formula": "reported_hours - expected_hours. Negative means underreported; positive means overreported."},
    {"metric": "Fictional billing at risk", "definition": "Illustrative value of underreported hours.", "formula": "max(expected_hours - reported_hours, 0) × fictional_hourly_rate."},
    {"metric": "Fictional overbilling exposure", "definition": "Illustrative value of overreported hours.", "formula": "max(reported_hours - expected_hours, 0) × fictional_hourly_rate."},
    {"metric": "Recovered hours", "definition": "Original underreported hours supported by correction evidence.", "formula": "min(max(corrected_hours - original_reported_hours, 0), original underreported hours)."},
    {"metric": "Correction rate", "definition": "Discrepancies with at least one recorded correction.", "formula": "Corrected discrepancy keys / all discrepancy keys."},
    {"metric": "Duplicate treatment", "definition": "Duplicate expected or reported keys are control findings.", "formula": "Duplicate keys are excluded from hours and fictional financial totals until corrected."},
]


def _context(report: dict) -> dict:
    return {
        **report,
        "as_of": report["run"]["run_at"][:10],
        "filters": ReportFilters(),
    }


def build_capacity_workbook(report: dict) -> bytes:
    """Create a styled capacity-compliance evidence workbook."""
    context = _context(report)
    reconciliation_rows = [
        {
            **row,
            "workflow_label": case_workflow_label(
                "CAPACITY_COMPLIANCE", discrepancy_type=row["discrepancy_type"]
            ),
        }
        for row in report["reconciliations"]
    ]
    workflow_by_case = {
        row["case_id"]: row["workflow_label"]
        for row in reconciliation_rows
        if row.get("case_id")
    }

    def with_workflow(rows: list[dict]) -> list[dict]:
        return [
            {
                **row,
                "workflow_label": workflow_by_case.get(
                    row.get("case_id"), "Workforce compliance"
                ),
            }
            for row in rows
        ]

    workbook = Workbook()
    summary = workbook.active
    summary.title = "Capacity Summary"
    _title_block(summary, "PeopleOps Assurance Lab capacity compliance summary", context, 6)
    summary["A4"] = "Metric"
    summary["B4"] = "Value"
    summary["C4"] = "Interpretation"
    for cell in summary[4][:3]:
        cell.fill = PatternFill("solid", fgColor=TEAL)
        cell.font = Font(name="Aptos", size=10, bold=True, color=WHITE)
    metrics = report["metrics"]
    rows = [
        ("Total reconciliation keys", metrics["total_records"], "Unique fictional employee and weekly reporting-period keys."),
        ("Compliant records", metrics["compliant_records"], "Expected and reported hours match within 0.01 hours."),
        ("Discrepancies", metrics["discrepancies"], "Keys requiring investigation through a shared PeopleOps Assurance Lab case."),
        ("Compliance rate", metrics["compliance_rate"], "Compliant keys divided by all reconciliation keys."),
        ("Missing timecards", metrics["missing"], "Expected record exists but no reported record exists."),
        ("Duplicate keys", metrics["duplicates"], "Duplicate expected or reported rows; excluded from totals."),
        ("Underreported", metrics["underreported"], "Reported hours are lower than expected hours."),
        ("Overreported", metrics["overreported"], "Reported hours are higher than expected hours."),
        ("Unmatched reported", metrics["unmatched"], "Reported record exists without an expected record."),
        ("Expected hours", metrics["expected_hours"], "Valid non-duplicate expected hours."),
        ("Reported hours", metrics["reported_hours"], "Valid non-duplicate reported hours."),
        ("Net difference in hours", metrics["net_variance_hours"], "Reported hours minus expected hours."),
        ("Fictional billing at risk", metrics["fictional_billing_at_risk"], "Illustrative underreporting value only."),
        ("Fictional overbilling exposure", metrics["fictional_overbilling_exposure"], "Illustrative overreporting value only."),
        ("Corrected discrepancies", metrics["corrected_discrepancies"], "Discrepancies with correction evidence."),
        ("Correction rate", metrics["correction_rate"], "Corrected discrepancies divided by all discrepancies."),
        ("Recovered hours", metrics["recovered_hours"], "Underreported hours supported by correction evidence."),
    ]
    for row_index, (label, value, interpretation) in enumerate(rows, 5):
        summary.cell(row_index, 1, label)
        summary.cell(row_index, 2, "Not available" if value is None else value)
        summary.cell(row_index, 3, interpretation)
        summary.cell(row_index, 3).alignment = Alignment(wrap_text=True, vertical="top")
        if label in {"Compliance rate", "Correction rate"} and value is not None:
            summary.cell(row_index, 2).number_format = "0.0%"
        if "Fictional" in label:
            summary.cell(row_index, 2).number_format = '$#,##0.00;[Red]-$#,##0.00'
    summary["A23"] = "Source batches"
    summary["A23"].font = Font(bold=True, color=NAVY)
    summary["B23"] = f"Expected: {report['run']['expected_batch_id']} ({report['run']['expected_file']}); Reported: {report['run']['reported_batch_id']} ({report['run']['reported_file']})"
    summary.merge_cells("B23:F23")
    summary.column_dimensions["A"].width = 38
    summary.column_dimensions["B"].width = 22
    summary.column_dimensions["C"].width = 70
    summary.freeze_panes = "A5"

    _add_table_sheet(
        workbook, name="Reconciliation Details", report=context, rows=reconciliation_rows, table_name="ReconciliationDetailsTable",
        columns=[("reconciliation_id", "Reconciliation ID"), ("workflow_label", "Workflow"), ("employee_id", "Employee ID"), ("employee_name", "Fictional employee"), ("reporting_period", "Reporting period"), ("expected_record_count", "Expected rows"), ("reported_record_count", "Reported rows"), ("expected_hours", "Expected hours"), ("reported_hours", "Reported hours"), ("variance_hours", "Difference in hours"), ("discrepancy_type", "Result"), ("severity", "Severity"), ("fictional_hourly_rate", "Fictional hourly rate"), ("fictional_billing_at_risk", "Fictional billing at risk"), ("fictional_overbilling_exposure", "Fictional overbilling exposure"), ("case_id", "Case ID"), ("case_status", "Case status"), ("owner_name", "Owner")],
    )
    _add_table_sheet(
        workbook, name="Discrepancy Cases", report=context, rows=with_workflow(report["discrepancy_cases"]), table_name="DiscrepancyCasesTable",
        columns=[("case_id", "Case ID"), ("workflow_label", "Workflow"), ("reconciliation_id", "Reconciliation ID"), ("employee_id", "Employee ID"), ("employee_name", "Fictional employee"), ("reporting_period", "Reporting period"), ("discrepancy_type", "Discrepancy"), ("severity", "Severity"), ("expected_hours", "Expected hours"), ("reported_hours", "Reported hours"), ("variance_hours", "Difference in hours"), ("case_status", "Case status"), ("owner_name", "Owner")],
    )
    _add_table_sheet(
        workbook, name="Open Exceptions", report=context, rows=with_workflow(report["open_exceptions"]), table_name="CapacityOpenExceptionsTable",
        columns=[("exception_id", "Exception ID"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("category", "Category"), ("description", "Description"), ("severity", "Severity"), ("status", "Status"), ("owner_id", "Owner ID"), ("due_date", "Deadline")],
    )
    _add_table_sheet(
        workbook, name="Investigation Notes", report=context, rows=with_workflow(report["investigation_notes"]), table_name="InvestigationNotesTable",
        columns=[("note_id", "Note ID"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("note", "Investigation note"), ("author_name", "Author"), ("created_at", "Created at (UTC)")],
    )
    reconciliation_by_id = {row["reconciliation_id"]: row for row in report["reconciliations"]}
    correction_rows = []
    for correction in report["corrections"]:
        source = reconciliation_by_id[correction["reconciliation_id"]]
        correction_rows.append({**correction, "case_id": source["case_id"], "workflow_label": workflow_by_case.get(source["case_id"], "Workforce compliance"), "employee_id": source["employee_id"], "reporting_period": source["reporting_period"], "original_reported_hours": source["reported_hours"], "expected_hours": source["expected_hours"], "corrected_variance_hours": correction["corrected_hours"] - source["expected_hours"] if source["expected_hours"] is not None else None})
    _add_table_sheet(
        workbook, name="Corrections and Recovery", report=context, rows=correction_rows, table_name="CorrectionsRecoveryTable",
        columns=[("correction_id", "Correction ID"), ("reconciliation_id", "Reconciliation ID"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("employee_id", "Employee ID"), ("reporting_period", "Reporting period"), ("expected_hours", "Expected hours"), ("original_reported_hours", "Original reported hours"), ("corrected_hours", "Corrected hours"), ("corrected_variance_hours", "Corrected difference"), ("recovered_hours", "Recovered hours"), ("evidence", "Correction evidence"), ("actor_name", "Recorded by"), ("created_at", "Created at (UTC)")],
    )
    validation_rows = [
        {"data_type": "Expected capacity", "batch_id": report["run"]["expected_batch_id"], "file_name": report["run"]["expected_file"], "row_count": report["run"]["expected_row_count"], "sha256": report["run"]["expected_sha256"], "imported_at": report["run"]["expected_imported_at"], "validation_result": "Accepted — all rows passed schema and value validation"},
        {"data_type": "Reported timecard", "batch_id": report["run"]["reported_batch_id"], "file_name": report["run"]["reported_file"], "row_count": report["run"]["reported_row_count"], "sha256": report["run"]["reported_sha256"], "imported_at": report["run"]["reported_imported_at"], "validation_result": "Accepted — all rows passed schema and value validation"},
    ]
    _add_table_sheet(
        workbook, name="Import Validation", report=context, rows=validation_rows, table_name="ImportValidationTable",
        columns=[("data_type", "Data type"), ("batch_id", "Batch ID"), ("file_name", "Source file"), ("row_count", "Accepted rows"), ("sha256", "SHA-256 file fingerprint"), ("imported_at", "Imported at (UTC)"), ("validation_result", "Validation result")],
    )
    _add_table_sheet(
        workbook, name="Metric Definitions", report=context, rows=CAPACITY_METRIC_DEFINITIONS, table_name="CapacityMetricDefinitionsTable",
        columns=[("metric", "Metric"), ("definition", "Definition"), ("formula", "Formula and treatment")],
    )
    workbook.properties.title = "PeopleOps Assurance Lab capacity compliance report"
    workbook.properties.subject = "Synthetic capacity and timecard reconciliation"
    workbook.properties.creator = "PeopleOps Assurance Lab"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
