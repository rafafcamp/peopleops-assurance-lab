"""Employee lifecycle queue, monitoring, creation, and case drill-through."""

from datetime import date

import pandas as pd
import streamlit as st

from opsguard.case_service import RISK_LEVELS, ValidationError, list_people
from opsguard.database import connect
from opsguard.lifecycle_service import (
    build_lifecycle_queue,
    create_fictional_employee_onboarding,
    create_lifecycle_case,
)
from opsguard.synthetic_data import FICTIONAL_LOCATIONS, FICTIONAL_TEAMS
from opsguard.ui.helpers import humanize, person_labels, set_flash, show_flash
from opsguard.workflow_labels import case_workflow_label


st.header("Employee lifecycle")
st.caption("Primary PeopleOps Assurance Lab workflow")
st.write(
    "Monitor fictional onboarding and offboarding work, identify cases needing attention, "
    "and create new lifecycle cases. Open an individual case in Case workspace to process "
    "its controls, tasks, approvals, exceptions, notes, status and history."
)
show_flash()

with connect() as database:
    employees = list_people(database, roles=("EMPLOYEE",))
    managers = list_people(database, roles=("MANAGER",))
    owners = list_people(database, roles=("OPERATIONS",))

employee_labels = person_labels(employees)
manager_labels = person_labels(managers)
owner_labels = person_labels(owners)

mode = st.segmented_control(
    "Lifecycle area",
    ("Workflow queue", "Create lifecycle case"),
    default="Workflow queue",
    key="lifecycle_mode",
)

if mode == "Create lifecycle case":
    st.subheader("Create onboarding or offboarding case")
    st.write(
        "The new case receives hardware, application access, building access and "
        "market-data controls. All case processing then happens in Case workspace."
    )
    employee_source = st.segmented_control(
        "Employee source",
        ("Existing fictional employee", "New fictional employee"),
        default="Existing fictional employee",
        help=(
            "Choose New fictional employee for a synthetic new hire who is not yet in "
            "PeopleOps Assurance Lab. New people can only begin an onboarding workflow."
        ),
    )
    creating_new_employee = employee_source == "New fictional employee"
    if creating_new_employee:
        st.info(
            "New fictional employee: PeopleOps Assurance Lab will create a synthetic employee record and "
            "its onboarding case with four controls in one reviewed action."
        )
    with st.form(
        f"create_lifecycle_case_form_{'new' if creating_new_employee else 'existing'}",
        clear_on_submit=True,
    ):
        actor_id = st.selectbox(
            "Creating analyst",
            list(owner_labels),
            format_func=owner_labels.get,
            help="This fictional Operations owner is recorded in audit history.",
        )
        if creating_new_employee:
            event_type = "ONBOARDING"
            st.text_input("Lifecycle event type", value="Onboarding", disabled=True)
            new_employee_name = st.text_input(
                "Fictional employee full name",
                placeholder="Jane Smith",
                max_chars=120,
                help="Use a made-up first and last name only.",
            )
            manager_id = st.selectbox(
                "Fictional manager",
                list(manager_labels),
                format_func=manager_labels.get,
            )
            team = st.selectbox("Fictional team", FICTIONAL_TEAMS)
            location = st.selectbox("Fictional location", FICTIONAL_LOCATIONS)
            subject_id = None
        else:
            event_type = st.segmented_control(
                "Event type", ("ONBOARDING", "OFFBOARDING"), format_func=humanize
            )
            subject_id = st.selectbox(
                "Fictional employee", list(employee_labels), format_func=employee_labels.get
            )
        owner_id = st.selectbox(
            "Operations owner", list(owner_labels), format_func=owner_labels.get
        )
        effective_date = st.date_input(
            "Start or termination date",
            value=date.today(),
            help="The standard controls initially use this date as their deadline.",
        )
        risk_level = st.selectbox(
            "Initial risk level", RISK_LEVELS, format_func=humanize, index=1
        )
        submitted = st.form_submit_button(
            "Create lifecycle case", type="primary", icon=":material/person_add:"
        )

    if submitted:
        if not creating_new_employee and event_type is None:
            st.error("Select Onboarding or Offboarding.")
        else:
            try:
                with connect() as database:
                    if creating_new_employee:
                        person_id, case_id = create_fictional_employee_onboarding(
                            database,
                            full_name=new_employee_name,
                            team=team,
                            location=location,
                            manager_id=manager_id,
                            owner_id=owner_id,
                            effective_date=effective_date,
                            risk_level=risk_level,
                            actor_id=actor_id,
                        )
                    else:
                        case_id = create_lifecycle_case(
                            database,
                            event_type=event_type,
                            subject_person_id=subject_id,
                            owner_id=owner_id,
                            effective_date=effective_date,
                            risk_level=risk_level,
                            actor_id=actor_id,
                        )
                st.session_state["selected_case_id"] = case_id
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                creation_detail = (
                    f"Fictional employee {person_id} and onboarding case {case_id} were created"
                    if creating_new_employee
                    else f"Lifecycle case {case_id} was created"
                )
                set_flash(f"{creation_detail} with four controls. It is ready in Case workspace.")
                st.switch_page("app_pages/case_workspace.py")
            except ValidationError as error:
                st.error(str(error))
else:
    as_of = st.date_input(
        "Control date",
        value=date.today(),
        key="lifecycle_queue_as_of",
        help="Queue deadlines and fictional avoidable costs use this date.",
    )
    with connect() as database:
        queue = build_lifecycle_queue(database, as_of=as_of)

    if not queue:
        st.info("No employee lifecycle cases are available.")
        st.stop()

    open_rows = [row for row in queue if row["status"] != "CLOSED"]
    with st.container(horizontal=True):
        st.metric("Open lifecycle cases", len(open_rows), border=True)
        st.metric(
            "Cases with overdue items",
            sum(row["overdue_items"] > 0 for row in open_rows),
            border=True,
        )
        st.metric(
            "Cases missing approvals",
            sum(row["pending_approvals"] > 0 for row in open_rows),
            border=True,
        )
        st.metric(
            "Access remaining after termination",
            sum(row["access_remaining"] for row in open_rows),
            border=True,
        )

    with st.container(border=True):
        st.subheader("Queue filters")
        event_filter = st.pills(
            "Lifecycle event",
            ("ONBOARDING", "OFFBOARDING"),
            format_func=humanize,
            selection_mode="multi",
            key="lifecycle_event_filter",
        )
        status_filter = st.pills(
            "Case status",
            ("OPEN", "IN_PROGRESS", "CLOSED"),
            format_func=humanize,
            selection_mode="multi",
            key="lifecycle_status_filter",
        )
        attention_filter = st.segmented_control(
            "Attention",
            ("All cases", "Needs attention"),
            default="All cases",
            help="Needs attention means overdue evidence, missing approval, access remaining, or outstanding equipment.",
        )

    filtered = [
        row
        for row in queue
        if (not event_filter or row["event_type"] in event_filter)
        and (not status_filter or row["status"] in status_filter)
        and (
            attention_filter != "Needs attention"
            or row["overdue_items"] > 0
            or row["pending_approvals"] > 0
            or row["access_remaining"] > 0
            or row["outstanding_equipment"] > 0
        )
    ]

    st.subheader("Lifecycle workflow queue")
    if not filtered:
        st.info("No lifecycle cases match the selected filters.")
        st.stop()

    display = pd.DataFrame(
        [
            {
                "case_id": row["case_id"],
                "workflow": case_workflow_label(
                    "EMPLOYEE_LIFECYCLE", lifecycle_event_type=row["event_type"]
                ),
                "employee": row["subject_name"],
                "status": humanize(row["status"]),
                "risk": humanize(row["risk_level"]),
                "owner": row["owner_name"],
                "effective_date": row["effective_date"],
                "completion": row["completion"],
                "overdue_items": row["overdue_items"],
                "pending_approvals": row["pending_approvals"],
                "access_remaining": row["access_remaining"],
                "outstanding_equipment": row["outstanding_equipment"],
                "avoidable_cost": row["avoidable_cost"],
            }
            for row in filtered
        ]
    )
    st.dataframe(
        display,
        column_config={
            "case_id": st.column_config.TextColumn("Case", pinned=True),
            "workflow": st.column_config.TextColumn("Workflow", pinned=True),
            "employee": st.column_config.TextColumn("Employee", pinned=True),
            "status": "Status",
            "risk": "Risk",
            "owner": "Owner",
            "effective_date": st.column_config.DateColumn("Start/termination date"),
            "completion": "Required controls complete",
            "overdue_items": st.column_config.NumberColumn("Overdue items", format="%d"),
            "pending_approvals": st.column_config.NumberColumn("Missing approvals", format="%d"),
            "access_remaining": st.column_config.NumberColumn("Access remaining", format="%d"),
            "outstanding_equipment": st.column_config.NumberColumn("Equipment outstanding", format="%d"),
            "avoidable_cost": st.column_config.NumberColumn("Potential avoidable cost (fictional)", format="$%.2f"),
        },
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "This page monitors the workflow. Select a case below to perform case-level work. "
        "All financial values are fictional."
    )

    case_labels = {
        row["case_id"]: (
            f'{row["case_id"]} · '
            f'{case_workflow_label("EMPLOYEE_LIFECYCLE", lifecycle_event_type=row["event_type"])} '
            f'· {row["subject_name"]}'
        )
        for row in filtered
    }
    selected_case_id = st.selectbox(
        "Case to process", list(case_labels), format_func=case_labels.get
    )
    if st.button(
        f"Open {selected_case_id} in Case workspace",
        type="primary",
        icon=":material/open_in_new:",
    ):
        st.session_state["selected_case_id"] = selected_case_id
        st.session_state["workspace_mode"] = "Manage cases"
        st.session_state["case_status_filter"] = []
        st.switch_page("app_pages/case_workspace.py")
