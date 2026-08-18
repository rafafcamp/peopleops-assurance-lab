"""Management-ready employee lifecycle dashboard and Excel export."""

from datetime import date

import pandas as pd
import streamlit as st

from opsguard.database import connect
from opsguard.excel_reporting import build_management_workbook
from opsguard.reporting_service import ReportFilters, build_management_report, get_filter_options
from opsguard.ui.helpers import humanize


st.header("Management reporting")
st.write(
    "Review employee-lifecycle control performance, focus on exceptions, and download "
    "a filter-matched Excel evidence pack. All costs and records are fictional."
)

with connect() as database:
    options = get_filter_options(database)
    owners = {
        row["person_id"]: row["full_name"]
        for row in database.execute(
            "SELECT person_id, full_name FROM people WHERE role IN ('OPERATIONS', 'MANAGER') ORDER BY full_name"
        )
    }
    effective_dates = database.execute(
        "SELECT MIN(effective_date), MAX(effective_date) FROM cases"
    ).fetchone()

minimum_date = date.fromisoformat(effective_dates[0]) if effective_dates[0] else date.today()
maximum_date = date.fromisoformat(effective_dates[1]) if effective_dates[1] else date.today()

with st.expander("Report filters", expanded=True):
    st.caption("Leave a filter empty to include every available value.")
    with st.form("management_report_filters", border=False):
        workflows = st.multiselect(
            "Workflow",
            options=options["workflows"],
            default=[
                value for value in options["workflows"] if value in {"ONBOARDING", "OFFBOARDING"}
            ],
            format_func=humanize,
            key="report_workflows",
        )
        teams = st.multiselect("Team", options=options["teams"], key="report_teams")
        locations = st.multiselect(
            "Location", options=options["locations"], key="report_locations"
        )
        selected_owners = st.multiselect(
            "Case owner",
            options=options["owners"],
            format_func=lambda value: owners.get(value, value),
            key="report_owners",
        )
        statuses = st.multiselect(
            "Case status",
            options=options["statuses"],
            format_func=humanize,
            key="report_statuses",
        )
        risks = st.multiselect(
            "Risk level",
            options=options["risks"],
            format_func=humanize,
            key="report_risks",
        )
        effective_range = st.date_input(
            "Case effective-date range",
            value=(minimum_date, maximum_date),
            key="report_effective_range",
            help="Both endpoints are included.",
        )
        as_of = st.date_input(
            "Control as-of date",
            value=date.today(),
            key="report_as_of",
            help="Overdue and SLA calculations are evaluated at the end of this date.",
        )
        st.form_submit_button(
            "Apply filters", type="primary", icon=":material/filter_alt:"
        )

if len(effective_range) == 2:
    date_from, date_to = effective_range
else:
    date_from = date_to = effective_range[0]

filters = ReportFilters(
    workflows=tuple(workflows),
    teams=tuple(teams),
    locations=tuple(locations),
    owners=tuple(selected_owners),
    statuses=tuple(statuses),
    risks=tuple(risks),
    date_from=date_from.isoformat(),
    date_to=date_to.isoformat(),
)

with connect() as database:
    report = build_management_report(database, filters=filters, as_of=as_of)

metrics = report["metrics"]
st.subheader("Executive dashboard")
st.caption(
    f"Control position as of {report['as_of']}. The current filters include "
    f"{len(report['case_details'])} cases."
)

with st.container(horizontal=True):
    st.metric("Open cases", metrics["open_cases"], border=True)
    st.metric("Open and overdue", metrics["overdue_cases"], border=True)
    st.metric("High-risk exceptions", metrics["high_risk_exceptions"], border=True)
    st.metric("Missing approvals", metrics["missing_approvals"], border=True)

with st.container(horizontal=True):
    sla_value = (
        "Not available"
        if metrics["sla_compliance"] is None
        else f'{metrics["sla_compliance"]:.1%}'
    )
    completion_value = (
        "Not available"
        if metrics["average_completion_days"] is None
        else f'{metrics["average_completion_days"]:.1f} days'
    )
    st.metric(
        "SLA compliance",
        sla_value,
        border=True,
        help=f'{metrics["sla_on_time"]} on-time items of {metrics["sla_eligible"]} eligible items.',
    )
    st.metric(
        "Average completion time",
        completion_value,
        border=True,
        help=f'{metrics["completion_coverage"]} of {metrics["closed_cases"]} closed cases have a recorded closure timestamp.',
    )
    st.metric("Access remaining after termination", metrics["access_remaining"], border=True)
    st.metric("Outstanding equipment", metrics["outstanding_equipment"], border=True)

st.info(
    "Text summary: "
    f'{metrics["onboarding_cases"]} onboarding cases and {metrics["offboarding_cases"]} '
    f'offboarding cases are in scope. {metrics["overdue_cases"]} open cases have overdue '
    f'evidence; {metrics["access_remaining"]} access items and '
    f'{metrics["outstanding_equipment"]} equipment items remain after a termination date.'
)

st.subheader("Fictional cost exposure")
st.warning("Every rate and financial value on this page is fictional and for demonstration only.")
with st.container(horizontal=True):
    st.metric(
        "Configured one-time cost (fictional)",
        f'${metrics["fictional_one_time_cost"]:,.2f}',
        border=True,
    )
    st.metric(
        "Monthly subscription exposure (fictional)",
        f'${metrics["fictional_monthly_cost"]:,.2f}',
        border=True,
    )
    st.metric(
        "Potential avoidable cost (fictional)",
        f'${metrics["fictional_avoidable_cost"]:,.2f}',
        border=True,
    )

case_frame = pd.DataFrame(report["case_details"])
if not case_frame.empty:
    chart_data = (
        case_frame.groupby(["workflow_label", "status"], as_index=False)
        .size()
        .rename(columns={"workflow_label": "Workflow", "status": "Status", "size": "Cases"})
    )
    with st.container(border=True):
        st.subheader("Cases by workflow and status")
        st.bar_chart(
            chart_data,
            x="Workflow",
            y="Cases",
            color="Status",
            x_label="Workflow",
            y_label="Number of cases",
        )
        chart_summary = ", ".join(
            f'{humanize(row["Status"])} {humanize(row["Workflow"])}: {row["Cases"]}'
            for _, row in chart_data.iterrows()
        )
        st.caption(f"Chart text summary: {chart_summary}.")
else:
    st.info("No cases match the selected filters. Adjust the filters to view metrics.")

st.subheader("Metric drill-down")
drilldown_choice = st.selectbox(
    "Cases to inspect",
    options=list(report["drilldowns"]),
    key="management_drilldown",
)
drilldown_ids = report["drilldowns"][drilldown_choice]
drilldown_rows = [row for row in report["case_details"] if row["case_id"] in drilldown_ids]
if drilldown_rows:
    drilldown_frame = pd.DataFrame(drilldown_rows)[
        [
            "case_id",
            "workflow_label",
            "case_type",
            "title",
            "owner_name",
            "team",
            "location",
            "status",
            "risk_level",
            "effective_date",
            "overdue",
        ]
    ]
    selection = st.dataframe(
        drilldown_frame,
        column_config={
            "case_id": "Case ID",
            "workflow_label": st.column_config.TextColumn("Workflow", pinned=True),
            "case_type": "Case type",
            "title": st.column_config.TextColumn("Case title", pinned=True),
            "owner_name": "Owner",
            "team": "Team",
            "location": "Location",
            "status": "Status",
            "risk_level": "Risk",
            "effective_date": st.column_config.DateColumn("Effective date"),
            "overdue": "Overdue",
        },
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="management_case_table",
    )
    selected_rows = selection.selection.rows
    if selected_rows:
        selected_case_id = drilldown_frame.iloc[selected_rows[0]]["case_id"]
        if st.button(
            f"Open {selected_case_id} in Case workspace",
            icon=":material/open_in_new:",
        ):
            st.session_state["selected_case_id"] = selected_case_id
            st.session_state["workspace_mode"] = "Manage cases"
            st.session_state["case_status_filter"] = []
            st.switch_page("app_pages/case_workspace.py")
    else:
        st.caption("Select one row to open that case in the Case workspace.")
else:
    st.info(f"No cases match the ‘{drilldown_choice}’ drill-down.")

with st.expander("Metric definitions"):
    st.dataframe(
        pd.DataFrame(report["metric_definitions"]),
        column_config={
            "metric": st.column_config.TextColumn("Metric", pinned=True),
            "definition": st.column_config.TextColumn("Plain-language definition"),
            "formula": st.column_config.TextColumn("Formula and treatment"),
        },
        hide_index=True,
    )

st.subheader("Excel evidence pack")
st.write(
    "The workbook uses the same filters and control as-of date as this dashboard. It "
    "contains the executive summary, details, exceptions, overdue work, evidence, audit "
    "history, and metric definitions."
)
workbook_bytes = build_management_workbook(report)
st.download_button(
    "Download management report (.xlsx)",
    data=workbook_bytes,
    file_name=f"peopleops-assurance-management-{report['as_of']}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    icon=":material/download:",
    on_click="ignore",
)
