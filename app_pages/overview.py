"""Phase 2 operational overview page."""

import pandas as pd
import streamlit as st
from datetime import date

from opsguard.database import connect, table_count
from opsguard.case_service import get_operational_counts, list_cases
from opsguard.lifecycle_service import list_lifecycle_cases, list_lifecycle_items
from opsguard.workflow_labels import workflow_label_for_case


st.header("Operational overview")
st.write(
    "PeopleOps Assurance Lab's primary workflow controls fictional employee onboarding and offboarding. "
    "This page summarizes its cases, deadlines, approvals, exceptions and evidence. "
    "Status and risk are always written as text and never communicated by color alone."
)

with connect() as database:
    counts = get_operational_counts(database)
    cases = list_cases(database)
    audit_total = table_count(database, "audit_events")
    lifecycle_cases = list_lifecycle_cases(database)
    all_lifecycle_items = [
        item
        for case in lifecycle_cases
        for item in list_lifecycle_items(database, case_id=case["case_id"], as_of=date.today())
    ]

case_column, task_column, approval_column, exception_column = st.columns(4)
case_column.metric("Open cases", counts["open_cases"])
task_column.metric("Open tasks", counts["open_tasks"])
approval_column.metric("Pending approvals", counts["pending_approvals"])
exception_column.metric("Open exceptions", counts["open_exceptions"])

with st.container(horizontal=True):
    st.metric("Lifecycle cases", len(lifecycle_cases), border=True)
    st.metric(
        "Overdue lifecycle items",
        sum(item["sla_state"] == "OVERDUE" for item in all_lifecycle_items),
        border=True,
    )

st.subheader("Workflow purpose")
with st.container(border=True):
    st.badge("Primary workflow", icon=":material/badge:", color="blue")
    st.markdown("**Employee lifecycle controls**")
    st.write(
        "Manage onboarding and offboarding evidence, assigned-manager approvals, access, "
        "equipment, deadlines, exceptions and avoidable fictional costs. Case workspace is "
        "the detailed processing area for each lifecycle case."
    )
    if st.button("Open employee lifecycle", icon=":material/arrow_forward:"):
        st.switch_page("app_pages/employee_lifecycle.py")

with st.container(border=True):
    st.badge("Secondary demonstration", icon=":material/account_tree:", color="gray")
    st.markdown("**Workforce capacity and timecard compliance**")
    st.write(
        "A separate synthetic workflow proves that the same case, task, exception, owner, "
        "deadline, audit and reporting foundation can support another operational control."
    )
    if st.button("Open workforce compliance", icon=":material/arrow_forward:"):
        st.switch_page("app_pages/capacity_compliance.py")
    st.metric(
        "Potential avoidable cost",
        f"${sum(item['avoidable_cost'] for item in all_lifecycle_items):,.2f}",
        border=True,
    )

st.subheader("Recent cases")
recent_cases = pd.DataFrame(
    [{**case, "workflow_label": workflow_label_for_case(case)} for case in cases[:10]]
)
st.dataframe(
    recent_cases,
    column_order=(
        "case_id",
        "workflow_label",
        "title",
        "subject_name",
        "status",
        "risk_level",
        "owner_name",
        "effective_date",
    ),
    column_config={
        "case_id": "Case ID",
        "workflow_label": st.column_config.TextColumn("Workflow", pinned=True),
        "title": st.column_config.TextColumn("Case", pinned=True),
        "subject_name": "Subject",
        "status": "Status",
        "risk_level": "Risk",
        "owner_name": "Owner",
        "effective_date": st.column_config.DateColumn("Effective date"),
    },
    hide_index=True,
    width="stretch",
)
st.caption(
    f"The table shows up to 10 of {len(cases)} fictional cases. "
    f"The permanent audit history currently contains {audit_total} events."
)

with st.container(border=True):
    st.subheader("What PeopleOps Assurance Lab demonstrates")
    st.write(
        "PeopleOps Assurance Lab centers on employee lifecycle controls and reuses its case foundation for "
        "one secondary workforce-compliance demonstration. Management reporting, Excel "
        "evidence packs and optional human-supervised AI assistance operate across the same "
        "controlled records. Important actions enter an append-only audit history."
    )
