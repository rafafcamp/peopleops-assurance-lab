"""Synthetic expected-capacity and reported-timecard compliance workflow."""

import pandas as pd
import streamlit as st

from opsguard.capacity_reporting import build_capacity_workbook
from opsguard.capacity_service import (
    add_case_note,
    build_capacity_report,
    list_reconciliation_runs,
    record_correction,
    resolution_type_for,
    run_reconciliation,
)
from opsguard.case_service import ValidationError, list_people
from opsguard.database import connect
from opsguard.import_service import ImportValidationError, import_file, list_import_batches
from opsguard.ui.helpers import humanize, person_labels, set_flash, show_flash
from opsguard.workflow_labels import case_workflow_label


def _set_capacity_area(area_name: str) -> None:
    st.session_state["capacity_area"] = area_name


st.header("Workforce compliance — capacity and timecards")
st.caption("Secondary workflow demonstrating reuse of the PeopleOps Assurance Lab control foundation")
st.write(
    "This separate synthetic workflow proves that PeopleOps Assurance Lab's case foundation can support "
    "controls beyond its primary employee-lifecycle workflow. Upload weekly expectations "
    "and reported hours, reconcile them, and investigate discrepancies through the same "
    "cases, tasks, exceptions, ownership, deadlines and audit history."
)
st.warning(
    "Synthetic data only. Every hourly rate, billing estimate, and financial value is fictional."
)
show_flash()

with st.container(horizontal=True):
    with st.container(border=True):
        st.markdown("**1. Upload and validate**")
        st.caption("Accept synthetic source records only after every row passes validation.")
    with st.container(border=True):
        st.markdown("**2. Reconcile and create controls**")
        st.caption("Match employee and period keys, then create cases for discrepancies.")
    with st.container(border=True):
        st.markdown("**3. Investigate and close**")
        st.caption("Record evidence, complete controls, and make a separate human closure decision.")

with connect() as database:
    actors = list_people(database, roles=("OPERATIONS", "MANAGER"))
    owners = list_people(database, roles=("OPERATIONS",))
actor_labels = person_labels(actors)
owner_labels = person_labels(owners)
actor_id = st.selectbox(
    "Acting fictional user",
    options=list(actor_labels),
    format_func=actor_labels.get,
    key="capacity_actor",
)

run_handoff = st.session_state.get("capacity_run_handoff")
if run_handoff:
    with st.container(border=True):
        st.subheader("Reconciliation complete — continue the investigation")
        st.write(
            f"{run_handoff['run_id']} is ready. Review its findings and confirm correction "
            "evidence for each discrepancy before closing any generated case."
        )
        if st.button(
            "Investigate this reconciliation",
            type="primary",
            icon=":material/arrow_forward:",
            key="open_capacity_run_handoff",
        ):
            st.session_state["capacity_area"] = "Investigate and report"
            st.session_state["capacity_selected_run"] = run_handoff["run_id"]
            st.session_state.pop("capacity_run_handoff", None)
            st.rerun()

area = st.segmented_control(
    "Capacity workflow area",
    options=("Upload files", "Run reconciliation", "Investigate and report"),
    default="Upload files",
    key="capacity_area",
)

if area == "Upload files":
    st.subheader("Upload synthetic files")
    st.write(
        "Accepted files are CSV or XLSX, up to 5 MB and 10,000 rows. Any invalid row "
        "blocks the entire import; duplicate keys are accepted so the reconciliation can "
        "identify them as control findings. Original files are not stored."
    )
    with st.container(border=True):
        with st.form("capacity_upload_form", clear_on_submit=True):
            data_type = st.selectbox(
                "File purpose",
                options=("EXPECTED_CAPACITY", "REPORTED_TIMECARD"),
                format_func=humanize,
            )
            upload = st.file_uploader(
                "Synthetic CSV or XLSX file",
                type=("csv", "xlsx"),
                help="Do not upload real employee or company information.",
            )
            synthetic_confirmed = st.checkbox(
                "I confirm this file contains synthetic data only."
            )
            upload_submitted = st.form_submit_button(
                "Validate and import", type="primary", icon=":material/upload_file:"
            )
        if upload_submitted:
            if upload is None:
                st.error("Select a CSV or XLSX file before importing.")
            else:
                try:
                    with connect() as database:
                        batch_id = import_file(
                            database,
                            data_type=data_type,
                            file_name=upload.name,
                            content=upload.getvalue(),
                            synthetic_confirmed=synthetic_confirmed,
                            actor_id=actor_id,
                        )
                    set_flash(f"Import {batch_id} passed validation and was stored.")
                    st.rerun()
                except ImportValidationError as error:
                    st.error("The import was not saved. Correct every issue and try again.")
                    for issue in error.errors[:20]:
                        st.write(f"- {issue}")
                except ValidationError as error:
                    st.error(str(error))

    st.subheader("Required columns")
    st.write("Expected capacity: `employee_id`, `reporting_period`, `expected_hours`, `fictional_hourly_rate`.")
    st.write("Reported timecard: `employee_id`, `reporting_period`, `reported_hours`.")
    st.caption("reporting_period must be an ISO Monday such as 2026-08-10; hours must be between 0 and 168.")

    with connect() as database:
        batches = list_import_batches(database)
    if batches:
        st.subheader("Accepted imports")
        expected_imports = sum(
            item["data_type"] == "EXPECTED_CAPACITY" for item in batches
        )
        reported_imports = sum(
            item["data_type"] == "REPORTED_TIMECARD" for item in batches
        )
        with st.container(horizontal=True):
            st.metric("Accepted expected-capacity files", expected_imports, border=True)
            st.metric("Accepted reported-timecard files", reported_imports, border=True)
        st.dataframe(
            pd.DataFrame(batches),
            column_order=("batch_id", "data_type", "file_name", "row_count", "imported_by_name", "imported_at", "file_sha256"),
            column_config={
                "batch_id": "Batch ID",
                "data_type": "Data type",
                "file_name": "Source file",
                "row_count": "Accepted rows",
                "imported_by_name": "Imported by",
                "imported_at": st.column_config.DatetimeColumn("Imported at (UTC)"),
                "file_sha256": st.column_config.TextColumn("SHA-256 fingerprint", width="large"),
            },
            hide_index=True,
        )
        if expected_imports and reported_imports:
            st.button(
                "Continue to reconciliation",
                type="primary",
                icon=":material/arrow_forward:",
                on_click=_set_capacity_area,
                args=("Run reconciliation",),
            )
        else:
            missing_file = (
                "expected-capacity"
                if not expected_imports
                else "reported-timecard"
            )
            st.info(
                f"Next step: upload at least one accepted {missing_file} file."
            )
    else:
        st.info("No capacity or timecard files have been imported yet.")

elif area == "Run reconciliation":
    st.subheader("Run reconciliation")
    with connect() as database:
        expected_batches = list_import_batches(database, "EXPECTED_CAPACITY")
        reported_batches = list_import_batches(database, "REPORTED_TIMECARD")
    if not expected_batches or not reported_batches:
        st.info("Import at least one expected-capacity file and one reported-timecard file first.")
        st.button(
            "Return to file upload",
            icon=":material/arrow_back:",
            on_click=_set_capacity_area,
            args=("Upload files",),
        )
        st.stop()
    expected_labels = {
        item["batch_id"]: f'{item["batch_id"]} — {item["file_name"]} — {item["row_count"]} rows'
        for item in expected_batches
    }
    reported_labels = {
        item["batch_id"]: f'{item["batch_id"]} — {item["file_name"]} — {item["row_count"]} rows'
        for item in reported_batches
    }
    with st.form("run_capacity_reconciliation"):
        expected_batch_id = st.selectbox(
            "Expected-capacity batch", options=list(expected_labels), format_func=expected_labels.get
        )
        reported_batch_id = st.selectbox(
            "Reported-timecard batch", options=list(reported_labels), format_func=reported_labels.get
        )
        owner_id = st.selectbox(
            "Discrepancy case owner", options=list(owner_labels), format_func=owner_labels.get
        )
        st.caption("High findings are due in 2 calendar days, Medium in 3, and Low in 5.")
        run_submitted = st.form_submit_button(
            "Reconcile and create discrepancy cases",
            type="primary",
            icon=":material/compare_arrows:",
        )
    if run_submitted:
        try:
            with connect() as database:
                run_id = run_reconciliation(
                    database,
                    expected_batch_id=expected_batch_id,
                    reported_batch_id=reported_batch_id,
                    owner_id=owner_id,
                    actor_id=actor_id,
                )
            set_flash(
                f"Workforce compliance reconciliation {run_id} completed. Discrepancies "
                "now have clearly labelled cases, tasks, exceptions, owners, and deadlines."
            )
            st.session_state["capacity_run_handoff"] = {"run_id": run_id}
            st.rerun()
        except ValidationError as error:
            st.error(str(error))

else:
    st.subheader("Investigate and report")
    with connect() as database:
        runs = list_reconciliation_runs(database)
    if not runs:
        st.info("No reconciliation runs are available yet.")
        st.stop()
    run_labels = {
        item["run_id"]: f'{item["run_id"]} — {item["expected_file"]} vs {item["reported_file"]}'
        for item in runs
    }
    if st.session_state.get("capacity_selected_run") not in run_labels:
        st.session_state["capacity_selected_run"] = next(iter(run_labels))
    selected_run_id = st.selectbox(
        "Reconciliation run",
        options=list(run_labels),
        format_func=run_labels.get,
        key="capacity_selected_run",
    )
    with connect() as database:
        report = build_capacity_report(database, selected_run_id)
    metrics = report["metrics"]

    st.subheader("Workforce compliance command center")
    compliance = (
        "Not available"
        if metrics["compliance_rate"] is None
        else f'{metrics["compliance_rate"]:.1%}'
    )
    with st.container(horizontal=True):
        st.metric("Compliance rate", compliance, border=True)
        st.metric("Open discrepancy cases", metrics["open_discrepancy_cases"], border=True)
        st.metric("High-priority findings", metrics["high_priority_findings"], border=True)
    with st.container(horizontal=True):
        st.metric("Overdue corrections", metrics["overdue_corrections"], border=True)
        st.metric("Recovered hours", f'{metrics["recovered_hours"]:,.2f}', border=True)
        st.metric(
            "Fictional billing exposure",
            f'${metrics["fictional_billing_at_risk"] + metrics["fictional_overbilling_exposure"]:,.2f}',
            border=True,
        )
    st.info(
        f"Management summary as of {report['as_of']}: {metrics['compliant_records']} of "
        f"{metrics['total_records']} employee-period keys are compliant. "
        f"{metrics['open_discrepancy_cases']} discrepancy case(s) remain open, including "
        f"{metrics['high_priority_findings']} High finding(s) and "
        f"{metrics['overdue_corrections']} overdue correction(s)."
    )

    breakdown = pd.DataFrame(
        [
            {"Result": humanize(name), "Records": metrics[key]}
            for name, key in (
                ("COMPLIANT", "compliant_records"),
                ("MISSING_TIMECARD", "missing"),
                ("DUPLICATE", "duplicates"),
                ("UNDERREPORTED", "underreported"),
                ("OVERREPORTED", "overreported"),
                ("UNMATCHED_REPORTED", "unmatched"),
            )
        ]
    )
    with st.container(border=True):
        st.subheader("What the reconciliation found")
        st.bar_chart(
            breakdown,
            x="Result",
            y="Records",
            x_label="Written result",
            y_label="Employee-period keys",
            horizontal=True,
        )
        st.caption(
            "Chart text summary: "
            + ", ".join(
                f'{row["Result"]}: {row["Records"]}'
                for _, row in breakdown.iterrows()
            )
            + "."
        )

    progress_breakdown = pd.DataFrame(
        [
            {"Control stage": "Needs review or overdue", "Cases": metrics["discrepancies"] - metrics["under_investigation"] - metrics["ready_for_closure_review"] - metrics["closed_discrepancies"]},
            {"Control stage": "Under investigation", "Cases": metrics["under_investigation"]},
            {"Control stage": "Correction confirmed", "Cases": metrics["ready_for_closure_review"]},
            {"Control stage": "Closed", "Cases": metrics["closed_discrepancies"]},
        ]
    )
    discrepancies = report["discrepancy_cases"]
    with st.container(border=True):
        st.subheader("Investigation and correction progress")
        st.bar_chart(
            progress_breakdown,
            x="Control stage",
            y="Cases",
            horizontal=True,
        )
        st.caption(
            "Chart text summary: "
            + ", ".join(
                f'{row["Control stage"]}: {row["Cases"]}'
                for _, row in progress_breakdown.iterrows()
            )
            + "."
        )

    with st.container(border=True):
        st.subheader("Fictional hours and financial impact")
        hours_frame = pd.DataFrame(
            [
                {"Measure": "Expected hours", "Hours": metrics["expected_hours"]},
                {"Measure": "Reported hours", "Hours": metrics["reported_hours"]},
            ]
        )
        st.bar_chart(hours_frame, x="Measure", y="Hours", horizontal=True)
        with st.container(horizontal=True):
            st.metric("Net difference in hours", f'{metrics["net_variance_hours"]:,.2f}', border=True)
            st.metric("Fictional billing at risk", f'${metrics["fictional_billing_at_risk"]:,.2f}', border=True)
            st.metric("Fictional overbilling exposure", f'${metrics["fictional_overbilling_exposure"]:,.2f}', border=True)
        st.caption(
            f"Chart text summary: expected {metrics['expected_hours']:,.2f} hours and "
            f"reported {metrics['reported_hours']:,.2f} hours, a net difference of "
            f"{metrics['net_variance_hours']:,.2f} hours. Every financial value is fictional."
        )

    st.subheader("Priority investigation queue")
    if discrepancies:
        severity_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, None: 3}
        priority_discrepancies = sorted(
            discrepancies,
            key=lambda row: (
                row["case_status"] == "CLOSED",
                row["days_overdue"] == 0,
                severity_order.get(row["severity"], 3),
                row["next_deadline"] or "9999-12-31",
                row["case_id"] or "",
            ),
        )
        queue_frame = pd.DataFrame(priority_discrepancies)
        st.dataframe(
            queue_frame,
            column_order=(
                "case_id",
                "employee_name",
                "discrepancy_type",
                "severity",
                "control_state",
                "next_deadline",
                "days_overdue",
                "owner_name",
                "next_action",
            ),
            column_config={
                "case_id": st.column_config.TextColumn("Case", pinned=True),
                "employee_name": "Fictional employee",
                "discrepancy_type": "Finding",
                "severity": "Severity",
                "control_state": "Control stage",
                "next_deadline": st.column_config.DateColumn("Next deadline"),
                "days_overdue": st.column_config.NumberColumn("Days overdue", format="%d"),
                "owner_name": "Owner",
                "next_action": "Recommended human action",
            },
            hide_index=True,
        )
        st.caption(
            "Queue order considers open status, overdue deadlines, severity and nearest due date. "
            "Written labels accompany every status; color is not required to understand priority."
        )
        case_labels = {
            row["reconciliation_id"]: (
                f'{row["case_id"]} · '
                f'{case_workflow_label("CAPACITY_COMPLIANCE", discrepancy_type=row["discrepancy_type"])} '
                f'· {row["employee_name"]} · {row["reconciliation_id"]}'
            )
            for row in priority_discrepancies
        }
        if st.session_state.get("capacity_selected_reconciliation") not in case_labels:
            st.session_state["capacity_selected_reconciliation"] = next(iter(case_labels))
        selected_reconciliation_id = st.selectbox(
            "Discrepancy to investigate",
            options=list(case_labels),
            format_func=case_labels.get,
            key="capacity_selected_reconciliation",
        )
        selected_discrepancy = next(
            row for row in discrepancies if row["reconciliation_id"] == selected_reconciliation_id
        )
        selected_notes = [
            item
            for item in report["investigation_notes"]
            if item["case_id"] == selected_discrepancy["case_id"]
        ]
        selected_corrections = [
            item
            for item in report["corrections"]
            if item["reconciliation_id"] == selected_reconciliation_id
        ]

        with st.container(border=True):
            st.subheader(
                f'{selected_discrepancy["case_id"]} — {humanize(selected_discrepancy["discrepancy_type"])}'
            )
            st.write(
                f'**Fictional employee:** {selected_discrepancy["employee_name"]} '
                f'({selected_discrepancy["employee_id"]})'
            )
            st.write(
                f'**Reporting period:** {selected_discrepancy["reporting_period"]}  '
                f'  **Owner:** {selected_discrepancy["owner_name"]}  '
                f'  **Severity:** {humanize(selected_discrepancy["severity"])}'
            )
            st.write(
                f'**Control stage:** {humanize(selected_discrepancy["control_state"])} — '
                f'{selected_discrepancy["next_action"]}'
            )
            if selected_discrepancy["days_overdue"]:
                st.error(
                    f'The next control deadline is overdue by {selected_discrepancy["days_overdue"]} day(s).'
                )
            elif selected_discrepancy["next_deadline"]:
                st.info(
                    f'Next control deadline: {selected_discrepancy["next_deadline"]}.'
                )

            with st.container(horizontal=True):
                st.metric(
                    "Expected hours",
                    "Not available"
                    if selected_discrepancy["expected_hours"] is None
                    else f'{selected_discrepancy["expected_hours"]:,.2f}',
                    border=True,
                )
                st.metric(
                    "Reported hours",
                    "Not available"
                    if selected_discrepancy["reported_hours"] is None
                    else f'{selected_discrepancy["reported_hours"]:,.2f}',
                    border=True,
                )
                st.metric(
                    "Difference in hours",
                    "Not available"
                    if selected_discrepancy["variance_hours"] is None
                    else f'{selected_discrepancy["variance_hours"]:,.2f}',
                    border=True,
                )

            finding_explanations = {
                "MISSING_TIMECARD": "Expected capacity exists, but no reported timecard matched the employee and period.",
                "UNMATCHED_REPORTED": "A reported timecard exists without a matching expected-capacity record.",
                "DUPLICATE_EXPECTED": "More than one expected-capacity record used the same employee and period key.",
                "DUPLICATE_REPORTED": "More than one reported-timecard record used the same employee and period key.",
                "UNDERREPORTED": "Reported hours are lower than expected hours by more than the 0.01-hour tolerance.",
                "OVERREPORTED": "Reported hours are higher than expected hours by more than the 0.01-hour tolerance.",
            }
            st.write(
                "**Why PeopleOps Assurance Lab classified it this way:** "
                + finding_explanations[selected_discrepancy["discrepancy_type"]]
            )
            st.write(
                f'**Synthetic source evidence:** {report["run"]["expected_batch_id"]} — '
                f'{report["run"]["expected_file"]}; {report["run"]["reported_batch_id"]} — '
                f'{report["run"]["reported_file"]}.'
            )

        with st.container(border=True):
            st.subheader("Control evidence timeline")
            controls_complete = (
                selected_discrepancy["open_task_count"] == 0
                and selected_discrepancy["open_exception_count"] == 0
                and bool(selected_corrections)
            )
            timeline = (
                ("Files accepted", True),
                ("Employee-period key reconciled", True),
                ("Discrepancy case and control work created", True),
                ("Investigation note recorded", bool(selected_notes)),
                ("Correction evidence confirmed", bool(selected_corrections)),
                ("Generated task and exception completed", controls_complete),
                ("Human closure decision recorded", selected_discrepancy["case_status"] == "CLOSED"),
            )
            first_pending_found = False
            for position, (stage, complete) in enumerate(timeline, start=1):
                if complete:
                    state = "Complete"
                elif not first_pending_found:
                    state = "Current step"
                    first_pending_found = True
                else:
                    state = "Pending"
                st.write(f"{position}. **{stage} — {state}**")
            if selected_corrections:
                latest = selected_corrections[-1]
                st.success(
                    f'Latest correction {latest["correction_id"]}: '
                    f'{humanize(latest["resolution_type"])}. Evidence: {latest["evidence"]}'
                )

        with st.container(horizontal=True):
            if st.button(
                f'Open {selected_discrepancy["case_id"]} in Case workspace',
                icon=":material/open_in_new:",
            ):
                st.session_state["selected_case_id"] = selected_discrepancy["case_id"]
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                st.switch_page("app_pages/case_workspace.py")
            if st.button(
                "Ask the agent to investigate this finding",
                icon=":material/search_insights:",
                key=f"agent_capacity_{selected_reconciliation_id}",
            ):
                st.session_state["agent_request_prefill"] = (
                    f'Investigate fictional workforce compliance case '
                    f'{selected_discrepancy["case_id"]}. Review its reconciliation '
                    f'{selected_reconciliation_id}, deadlines, correction evidence, controls '
                    "and audit history. Recommend the safest next human action."
                )
                st.switch_page("app_pages/operations_agent.py")

        with st.container(border=True):
            st.subheader("Record investigation notes")
            with st.form("capacity_note_form", clear_on_submit=True):
                note = st.text_area(
                    "Investigation note",
                    placeholder="Record the fictional investigation performed and evidence reviewed.",
                )
                note_submitted = st.form_submit_button(
                    "Add investigation note", icon=":material/note_add:"
                )
            if note_submitted:
                try:
                    with connect() as database:
                        add_case_note(
                            database,
                            case_id=selected_discrepancy["case_id"],
                            note=note,
                            actor_id=actor_id,
                        )
                    set_flash("Investigation note recorded in the case and audit history.")
                    st.rerun()
                except ValidationError as error:
                    st.error(str(error))

        with st.container(border=True):
            st.subheader("Confirm discrepancy correction")
            discrepancy_type = selected_discrepancy["discrepancy_type"]
            resolution_type = resolution_type_for(discrepancy_type)
            default_hours = selected_discrepancy["expected_hours"] or selected_discrepancy["reported_hours"] or 0.0
            if resolution_type == "HOURS_CORRECTED":
                hours_label = "Corrected reported hours"
                resolution_explanation = (
                    "Confirm that the corrected timecard now matches the expected hours."
                )
            elif resolution_type == "DUPLICATE_REMOVED":
                hours_label = "Canonical hours after removing the duplicate"
                resolution_explanation = (
                    "Confirm which synthetic record remains after the duplicate was removed."
                )
            else:
                hours_label = "Confirmed hours after unmatched-record disposition"
                resolution_explanation = (
                    "Record the reviewed hours after documenting why the unmatched record "
                    "was retained, reassigned, or corrected."
                )
            st.write(f"**Required resolution:** {humanize(resolution_type)}")
            st.write(resolution_explanation)
            with st.form("capacity_correction_form", clear_on_submit=True):
                corrected_hours = st.number_input(
                    hours_label,
                    min_value=0.0,
                    max_value=168.0,
                    value=float(default_hours),
                    step=0.25,
                    disabled=selected_discrepancy["case_status"] == "CLOSED",
                )
                correction_evidence = st.text_area(
                    "Correction evidence",
                    placeholder="Describe the synthetic corrected timecard or supporting review.",
                    disabled=selected_discrepancy["case_status"] == "CLOSED",
                )
                correction_submitted = st.form_submit_button(
                    "Confirm correction and complete control work",
                    type="primary",
                    icon=":material/fact_check:",
                    disabled=selected_discrepancy["case_status"] == "CLOSED",
                )
            if correction_submitted:
                try:
                    with connect() as database:
                        record_correction(
                            database,
                            reconciliation_id=selected_reconciliation_id,
                            corrected_hours=corrected_hours,
                            evidence=correction_evidence,
                            actor_id=actor_id,
                            resolution_type=resolution_type,
                        )
                    set_flash(
                        "Correction evidence was recorded, and the generated task and "
                        "exception were completed. Review closure readiness before closing the case."
                    )
                    st.session_state["capacity_case_handoff"] = {
                        "case_id": selected_discrepancy["case_id"]
                    }
                    st.rerun()
                except ValidationError as error:
                    st.error(str(error))
    else:
        st.success("Every reconciliation key is compliant; no discrepancy cases were created.")

    case_handoff = st.session_state.get("capacity_case_handoff")
    if case_handoff:
        with st.container(border=True):
            st.success(
                f"Correction controls for {case_handoff['case_id']} were updated."
            )
            if st.button(
                "Open and manage this case",
                type="primary",
                icon=":material/arrow_forward:",
                key="open_corrected_capacity_case",
            ):
                st.session_state["selected_case_id"] = case_handoff["case_id"]
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                st.session_state.pop("capacity_case_handoff", None)
                st.switch_page("app_pages/case_workspace.py")

    with st.expander("Investigation notes and corrections"):
        st.write(f'{len(report["investigation_notes"])} notes and {len(report["corrections"])} corrections are recorded for this run.')
        if report["investigation_notes"]:
            st.dataframe(pd.DataFrame(report["investigation_notes"]), hide_index=True)
        if report["corrections"]:
            st.dataframe(pd.DataFrame(report["corrections"]), hide_index=True)

    with st.expander("View every reconciliation record"):
        st.write(
            "This complete evidence table is retained for analysts who need record-level "
            "sorting and verification. The priority queue above is the recommended daily view."
        )
        detail_frame = pd.DataFrame(report["reconciliations"])
        detail_frame["workflow_label"] = detail_frame["discrepancy_type"].map(
            lambda value: case_workflow_label(
                "CAPACITY_COMPLIANCE", discrepancy_type=value
            )
        )
        st.dataframe(
            detail_frame,
            column_order=(
                "reconciliation_id",
                "workflow_label",
                "employee_id",
                "employee_name",
                "reporting_period",
                "expected_hours",
                "reported_hours",
                "variance_hours",
                "discrepancy_type",
                "severity",
                "control_state",
                "next_deadline",
                "days_overdue",
                "fictional_hourly_rate",
                "fictional_billing_at_risk",
                "fictional_overbilling_exposure",
                "case_id",
                "case_status",
                "owner_name",
            ),
            column_config={
                "reconciliation_id": "Reconciliation ID",
                "workflow_label": st.column_config.TextColumn("Workflow", pinned=True),
                "employee_id": "Employee ID",
                "employee_name": "Fictional employee",
                "reporting_period": st.column_config.DateColumn("Reporting period"),
                "expected_hours": st.column_config.NumberColumn("Expected hours", format="%.2f"),
                "reported_hours": st.column_config.NumberColumn("Reported hours", format="%.2f"),
                "variance_hours": st.column_config.NumberColumn("Difference in hours", format="%.2f"),
                "discrepancy_type": "Written result",
                "severity": "Severity",
                "control_state": "Control stage",
                "next_deadline": st.column_config.DateColumn("Next deadline"),
                "days_overdue": st.column_config.NumberColumn("Days overdue", format="%d"),
                "fictional_hourly_rate": st.column_config.NumberColumn("Fictional hourly rate", format="$%.2f"),
                "fictional_billing_at_risk": st.column_config.NumberColumn("Fictional billing at risk", format="$%.2f"),
                "fictional_overbilling_exposure": st.column_config.NumberColumn("Fictional overbilling exposure", format="$%.2f"),
                "case_id": "Case ID",
                "case_status": "Case status",
                "owner_name": "Owner",
            },
            hide_index=True,
        )

    st.subheader("Workforce compliance evidence pack")
    st.write("The workbook includes reconciliation details, discrepancy cases, open exceptions, notes, corrections, import validation, and formula definitions.")
    st.download_button(
        "Download capacity compliance report (.xlsx)",
        data=build_capacity_workbook(report),
        file_name=f"peopleops-assurance-capacity-{selected_run_id}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        icon=":material/download:",
        on_click="ignore",
    )
