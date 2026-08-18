"""Professional Excel export for the Phase 4 management report."""

from __future__ import annotations

import json
from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter


NAVY = "17324D"
TEAL = "087E8B"
PALE_BLUE = "EAF2F8"
PALE_AMBER = "FFF4CE"
PALE_RED = "FDE7E9"
PALE_GREEN = "E7F4E4"
WHITE = "FFFFFF"
TEXT = "1F2937"
THIN_GREY = Side(style="thin", color="D1D5DB")


def _display(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple, set)):
        return json.dumps(value, sort_keys=True, default=str)
    return value


def _cell_value(key: str, value: Any) -> Any:
    """Keep dates and timestamps sortable while preserving identifiers as text."""
    displayed = _display(value)
    if not isinstance(displayed, str) or not displayed:
        return displayed
    date_keys = {"effective_date", "due_date", "reporting_period"}
    datetime_keys = {
        "created_at",
        "updated_at",
        "closed_at",
        "completed_at",
        "occurred_at",
        "decided_at",
        "resolved_at",
        "imported_at",
        "expected_imported_at",
        "reported_imported_at",
        "completed_or_decided_at",
    }
    try:
        if key in date_keys:
            return date.fromisoformat(displayed[:10])
        if key in datetime_keys:
            parsed = datetime.fromisoformat(displayed)
            return parsed.replace(tzinfo=None)
    except ValueError:
        return displayed
    return displayed


def _filters_text(report: dict[str, Any]) -> str:
    filters = report["filters"]
    labels = []
    for name in ("workflows", "teams", "locations", "owners", "statuses", "risks"):
        value = getattr(filters, name)
        if value:
            labels.append(f"{name.replace('_', ' ').title()}: {', '.join(value)}")
    if filters.date_from or filters.date_to:
        labels.append(f"Effective date: {filters.date_from or 'Any'} to {filters.date_to or 'Any'}")
    return " | ".join(labels) or "All available records"


def _title_block(sheet, title: str, report: dict[str, Any], width: int) -> None:
    sheet.sheet_view.showGridLines = False
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(width, 2))
    title_cell = sheet.cell(1, 1, title)
    title_cell.fill = PatternFill("solid", fgColor=NAVY)
    title_cell.font = Font(name="Aptos Display", size=18, bold=True, color=WHITE)
    title_cell.alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 30
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(width, 2))
    context = sheet.cell(
        2,
        1,
        f"Synthetic data only | Control as-of date: {report['as_of']} | {_filters_text(report)}",
    )
    context.font = Font(name="Aptos", size=10, italic=True, color=TEXT)
    context.fill = PatternFill("solid", fgColor=PALE_BLUE)
    context.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[2].height = 30


def _add_table_sheet(
    workbook: Workbook,
    *,
    name: str,
    report: dict[str, Any],
    rows: list[dict[str, Any]],
    columns: list[tuple[str, str]],
    table_name: str,
) -> None:
    sheet = workbook.create_sheet(name)
    _title_block(sheet, name, report, len(columns))
    header_row = 4
    for column_index, (_, label) in enumerate(columns, 1):
        cell = sheet.cell(header_row, column_index, label)
        cell.fill = PatternFill("solid", fgColor=TEAL)
        cell.font = Font(name="Aptos", size=10, bold=True, color=WHITE)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[header_row].height = 28
    materialized = rows or [{}]
    wrapped_keys = {
        "title",
        "description",
        "details",
        "resolution_note",
        "formula",
        "definition",
        "note",
        "evidence",
        "validation_result",
        "sha256",
        "file_sha256",
        "control",
    }
    for row_index, row in enumerate(materialized, header_row + 1):
        for column_index, (key, _) in enumerate(columns, 1):
            cell = sheet.cell(row_index, column_index, _cell_value(key, row.get(key)))
            cell.font = Font(name="Aptos", size=10, color=TEXT)
            cell.alignment = Alignment(vertical="top", wrap_text=key in wrapped_keys)
            if key in {"effective_date", "due_date", "reporting_period"} and cell.value:
                cell.number_format = "yyyy-mm-dd"
            elif key in {"created_at", "updated_at", "closed_at", "completed_at", "occurred_at", "decided_at", "resolved_at", "imported_at", "completed_or_decided_at"} and cell.value:
                cell.number_format = "yyyy-mm-dd hh:mm:ss"
            elif any(token in key for token in ("cost", "rate", "billing", "exposure")) and isinstance(cell.value, (int, float)):
                cell.number_format = '$#,##0.00;[Red]-$#,##0.00'
            elif "hours" in key and isinstance(cell.value, (int, float)):
                cell.number_format = "0.00"
            if row_index % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F8FAFC")
        if any(len(str(_display(row.get(key, "")))) > 42 for key in wrapped_keys):
            sheet.row_dimensions[row_index].height = 34
    last_row = header_row + len(materialized)
    reference = f"A{header_row}:{get_column_letter(len(columns))}{last_row}"
    table = Table(displayName=table_name, ref=reference)
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    sheet.add_table(table)
    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = reference
    for column_index, (key, label) in enumerate(columns, 1):
        observed = [len(str(_display(row.get(key, "")))) for row in rows[:200]]
        width = min(max([len(label), *observed], default=len(label)) + 2, 42)
        if key in wrapped_keys:
            width = min(max(width, 24), 48)
        sheet.column_dimensions[get_column_letter(column_index)].width = width

    status_columns = [index for index, (key, _) in enumerate(columns, 1) if key in {"status", "severity", "risk_level", "overdue", "approval_status", "decision"}]
    for column_index in status_columns:
        letter = get_column_letter(column_index)
        area = f"{letter}{header_row + 1}:{letter}{last_row}"
        sheet.conditional_formatting.add(area, FormulaRule(formula=[f'OR({letter}{header_row + 1}="HIGH",{letter}{header_row + 1}="CRITICAL",{letter}{header_row + 1}="OPEN",{letter}{header_row + 1}="PENDING",{letter}{header_row + 1}="Yes")'], fill=PatternFill("solid", fgColor=PALE_RED)))
        sheet.conditional_formatting.add(area, FormulaRule(formula=[f'OR({letter}{header_row + 1}="CLOSED",{letter}{header_row + 1}="COMPLETE",{letter}{header_row + 1}="APPROVED",{letter}{header_row + 1}="RESOLVED",{letter}{header_row + 1}="No")'], fill=PatternFill("solid", fgColor=PALE_GREEN)))


def _evidence_rows(report: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in report["control_evidence"]:
        if "item_id" in item:
            rows.append(
                {
                    "record_type": "Lifecycle item",
                    "record_id": item["item_id"],
                    "case_id": item["case_id"],
                    "workflow_label": item["workflow_label"],
                    "control": item["item_name"],
                    "status": item["status"],
                    "approval_status": item["approval_status"],
                    "owner_or_approver": item["owner_name"],
                    "due_date": item["due_date"],
                    "completed_or_decided_at": item["completed_at"],
                }
            )
        else:
            rows.append(
                {
                    "record_type": "Human approval",
                    "record_id": item["approval_id"],
                    "case_id": item["case_id"],
                    "workflow_label": item["workflow_label"],
                    "control": item["summary"],
                    "status": item["decision"],
                    "approval_status": item["decision"],
                    "owner_or_approver": item["approver_name"],
                    "due_date": "",
                    "completed_or_decided_at": item["decided_at"],
                }
            )
    return rows


def build_management_workbook(report: dict[str, Any]) -> bytes:
    """Return a styled, filter-matched management workbook as XLSX bytes."""
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Executive Summary"
    _title_block(summary, "PeopleOps Assurance Lab executive summary", report, 6)
    summary.sheet_view.showGridLines = False
    summary["A4"] = "Metric"
    summary["B4"] = "Value"
    summary["C4"] = "Plain-language definition"
    for cell in summary[4][:3]:
        cell.fill = PatternFill("solid", fgColor=TEAL)
        cell.font = Font(name="Aptos", size=10, bold=True, color=WHITE)
    metrics = report["metrics"]
    definitions = {item["metric"]: item["definition"] for item in report["metric_definitions"]}
    summary_rows = [
        ("Onboarding cases", metrics["onboarding_cases"]),
        ("Offboarding cases", metrics["offboarding_cases"]),
        ("Open cases", metrics["open_cases"]),
        ("Open and overdue cases", metrics["overdue_cases"]),
        ("SLA compliance", metrics["sla_compliance"]),
        ("High-risk exceptions", metrics["high_risk_exceptions"]),
        ("Missing approvals", metrics["missing_approvals"]),
        ("Average completion time", metrics["average_completion_days"]),
        ("Access remaining after termination", metrics["access_remaining"]),
        ("Outstanding equipment", metrics["outstanding_equipment"]),
        ("Fictional one-time cost", metrics["fictional_one_time_cost"]),
        ("Fictional monthly subscription exposure", metrics["fictional_monthly_cost"]),
        ("Potential avoidable fictional cost", metrics["fictional_avoidable_cost"]),
    ]
    for row_index, (label, value) in enumerate(summary_rows, 5):
        summary.cell(row_index, 1, label)
        summary.cell(row_index, 2, "Not available" if value is None else value)
        summary.cell(row_index, 3, definitions[label])
        for cell in summary[row_index][:3]:
            cell.font = Font(name="Aptos", size=10, color=TEXT)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=THIN_GREY)
        if label in {"High-risk exceptions", "Missing approvals", "Access remaining after termination", "Outstanding equipment"} and value:
            summary.cell(row_index, 2).fill = PatternFill("solid", fgColor=PALE_AMBER)
        if label == "SLA compliance" and value is not None:
            summary.cell(row_index, 2).number_format = "0.0%"
        if label == "Average completion time" and value is not None:
            summary.cell(row_index, 2).number_format = '0.0 "days"'
        if "cost" in label.lower() or "exposure" in label.lower():
            summary.cell(row_index, 2).number_format = '$#,##0.00;[Red]-$#,##0.00'
    summary["A19"] = "Completion-time coverage"
    summary["B19"] = f"{metrics['completion_coverage']} of {metrics['closed_cases']} closed cases have a recorded closure timestamp."
    summary["A20"] = "SLA evidence coverage"
    summary["B20"] = f"{metrics['sla_on_time']} on time of {metrics['sla_eligible']} eligible required lifecycle items."
    summary.merge_cells("B19:F19")
    summary.merge_cells("B20:F20")
    for row in (19, 20):
        summary.cell(row, 1).font = Font(name="Aptos", bold=True, color=TEXT)
        summary.cell(row, 2).alignment = Alignment(wrap_text=True)
    summary.freeze_panes = "A5"
    summary.column_dimensions["A"].width = 42
    summary.column_dimensions["B"].width = 20
    summary.column_dimensions["C"].width = 72

    _add_table_sheet(
        workbook, name="Case Details", report=report, rows=report["case_details"], table_name="CaseDetailsTable",
        columns=[("case_id", "Case ID"), ("workflow_label", "Workflow"), ("case_type", "Case type"), ("title", "Case title"), ("subject_name", "Subject"), ("team", "Team"), ("location", "Location"), ("owner_name", "Owner"), ("status", "Status"), ("risk_level", "Risk"), ("effective_date", "Effective date"), ("created_at", "Created at (UTC)"), ("closed_at", "Closed at (UTC)"), ("open_tasks", "Open tasks"), ("pending_approvals", "Pending approvals"), ("open_exceptions", "Open exceptions"), ("overdue", "Overdue")],
    )
    _add_table_sheet(
        workbook, name="Open Exceptions", report=report, rows=report["open_exceptions"], table_name="OpenExceptionsTable",
        columns=[("exception_id", "Exception ID"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("case_title", "Case title"), ("category", "Category"), ("description", "Description"), ("severity", "Severity"), ("status", "Status"), ("owner_name", "Owner"), ("due_date", "Deadline"), ("source_rule", "Control rule"), ("escalation_level", "Escalation level")],
    )
    _add_table_sheet(
        workbook, name="Overdue Tasks", report=report, rows=report["overdue_tasks"], table_name="OverdueTasksTable",
        columns=[("record_type", "Record type"), ("record_id", "Record ID"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("title", "Task or control"), ("owner", "Owner"), ("due_date", "Deadline"), ("status", "Status"), ("days_overdue", "Days overdue")],
    )
    _add_table_sheet(
        workbook, name="Control Evidence", report=report, rows=_evidence_rows(report), table_name="ControlEvidenceTable",
        columns=[("record_type", "Evidence type"), ("record_id", "Record ID"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("control", "Control or request"), ("status", "Status"), ("approval_status", "Approval decision"), ("owner_or_approver", "Owner or approver"), ("due_date", "Deadline"), ("completed_or_decided_at", "Completed or decided at")],
    )
    _add_table_sheet(
        workbook, name="Audit History", report=report, rows=report["audit_history"], table_name="AuditHistoryTable",
        columns=[("audit_id", "Audit ID"), ("occurred_at", "Occurred at (UTC)"), ("case_id", "Case ID"), ("workflow_label", "Workflow"), ("entity_type", "Record type"), ("entity_id", "Record ID"), ("action", "Action"), ("actor_id", "Actor"), ("details", "Details")],
    )
    _add_table_sheet(
        workbook, name="Metric Definitions", report=report, rows=report["metric_definitions"], table_name="MetricDefinitionsTable",
        columns=[("metric", "Metric"), ("definition", "Definition"), ("formula", "Formula and treatment")],
    )
    workbook.properties.title = "PeopleOps Assurance Lab management report"
    workbook.properties.subject = "Synthetic employee lifecycle controls"
    workbook.properties.creator = "PeopleOps Assurance Lab"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def workbook_sheet_names(workbook_bytes: bytes) -> list[str]:
    """Read sheet names for lightweight automated verification."""
    return load_workbook(BytesIO(workbook_bytes), read_only=True).sheetnames
