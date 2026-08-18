"""Create and manage generic operational cases."""

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from opsguard.audit_service import list_audit_events
from opsguard.capacity_service import add_case_note, list_case_notes
from opsguard.case_service import (
    CASE_STATUSES,
    RISK_LEVELS,
    TASK_STATUSES,
    ValidationError,
    add_exception,
    add_task,
    change_case_status,
    change_task_status,
    create_case,
    decide_approval,
    get_case,
    get_case_closure_readiness,
    list_case_items,
    list_cases,
    list_people,
    reassign_case,
    request_approval,
    resolve_exception,
)
from opsguard.database import connect
from opsguard.ui.helpers import humanize, person_labels, set_flash, show_flash
from opsguard.ui.capacity_case_panel import render_capacity_case_panel
from opsguard.ui.lifecycle_case_panel import render_lifecycle_case_panel
from opsguard.workflow_labels import case_reference_label, workflow_label_for_case


st.header("Case workspace")
st.write(
    "Process any fictional case from one place. Case type-specific evidence appears beside "
    "the shared owner, status, tasks, approvals, exceptions, notes and audit history."
)
show_flash()

creation_handoff = st.session_state.get("case_creation_handoff")
if creation_handoff:
    with st.container(border=True):
        st.subheader("Case created — continue with its controls")
        st.write(
            f"**{creation_handoff['case_id']} — {creation_handoff['title']}** is Open. "
            "The next step is to assign work, record evidence and monitor closure readiness."
        )
        with st.container(horizontal=True):
            if st.button(
                "Open and manage this case",
                type="primary",
                icon=":material/arrow_forward:",
                key="open_created_case_handoff",
            ):
                st.session_state["selected_case_id"] = creation_handoff["case_id"]
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                st.session_state.pop("case_creation_handoff", None)
                st.rerun()
            if st.button(
                "Dismiss",
                icon=":material/close:",
                key="dismiss_created_case_handoff",
            ):
                st.session_state.pop("case_creation_handoff", None)
                st.rerun()

with connect() as database:
    employees = list_people(database, roles=("EMPLOYEE",))
    owners = list_people(database, roles=("OPERATIONS",))
    approvers = list_people(database, roles=("MANAGER",))
    cases = list_cases(database)

actors = owners + approvers
actor_labels = person_labels(actors)
employee_labels = person_labels(employees)
owner_labels = person_labels(owners)
approver_labels = person_labels(approvers)

actor_id = st.selectbox(
    "Acting as (fictional person)",
    options=list(actor_labels),
    format_func=actor_labels.get,
    key="workspace_actor",
    help="The selected fictional person is recorded as the human responsible for each action.",
)

workspace_mode = st.segmented_control(
    "Workspace mode",
    options=("Manage cases", "Create a case"),
    default="Manage cases",
    key="workspace_mode",
)

if workspace_mode == "Create a case":
    st.subheader("Create a case")
    with st.form("create_case_form", clear_on_submit=True):
        case_type = st.selectbox(
            "Case type",
            options=("GENERAL_OPERATIONS", "DATA_QUALITY", "COMPLIANCE_REVIEW"),
            format_func=humanize,
        )
        title = st.text_input(
            "Case title",
            placeholder="Example: Review missing fictional approval evidence",
        )
        subject_person_id = st.selectbox(
            "Subject person",
            options=list(employee_labels),
            format_func=employee_labels.get,
        )
        risk_level = st.selectbox(
            "Initial risk level", options=RISK_LEVELS, format_func=humanize
        )
        owner_id = st.selectbox(
            "Case owner", options=list(owner_labels), format_func=owner_labels.get
        )
        effective_date = st.date_input("Effective date", value=date.today())
        submitted = st.form_submit_button(
            "Create case", type="primary", icon=":material/add:"
        )

    if submitted:
        try:
            with connect() as database:
                new_case_id = create_case(
                    database,
                    case_type=case_type,
                    title=title,
                    subject_person_id=subject_person_id,
                    risk_level=risk_level,
                    owner_id=owner_id,
                    effective_date=effective_date,
                    actor_id=actor_id,
                )
            set_flash(
                f"{humanize(case_type)} case {new_case_id} was created and added to the audit history."
            )
            st.session_state["case_creation_handoff"] = {
                "case_id": new_case_id,
                "title": title.strip(),
            }
            st.rerun()
        except ValidationError as error:
            st.error(str(error))

else:
    if not cases:
        st.info("No cases are available. Choose ‘Create a case’ to add the first one.")
        st.stop()

    status_filter = st.pills(
        "Filter by status",
        options=CASE_STATUSES,
        format_func=humanize,
        selection_mode="multi",
        key="case_status_filter",
    )
    filtered_cases = [
        case for case in cases if not status_filter or case["status"] in status_filter
    ]
    if not filtered_cases:
        st.info("No cases match the selected status filter.")
        st.stop()

    case_labels = {
        case["case_id"]: case_reference_label(case) for case in filtered_cases
    }
    if st.session_state.get("selected_case_id") not in case_labels:
        st.session_state["selected_case_id"] = next(iter(case_labels))
    selected_case_id = st.selectbox(
        "Select a case",
        options=list(case_labels),
        format_func=case_labels.get,
        key="selected_case_id",
    )

    with connect() as database:
        selected_case = get_case(database, selected_case_id)
        tasks = list_case_items(database, table="tasks", case_id=selected_case_id)
        approvals = list_case_items(database, table="approvals", case_id=selected_case_id)
        exceptions = list_case_items(database, table="exceptions", case_id=selected_case_id)
        notes = list_case_notes(database, case_id=selected_case_id)
        audit_events = list_audit_events(database, case_id=selected_case_id, limit=100)
        closure_readiness = get_case_closure_readiness(
            database, case_id=selected_case_id
        )

    with st.container(border=True):
        st.subheader(selected_case["title"])
        details = st.columns(4)
        details[0].metric("Status", humanize(selected_case["status"]))
        details[1].metric("Risk", humanize(selected_case["risk_level"]))
        details[2].metric("Open tasks", sum(item["status"] != "COMPLETE" for item in tasks))
        details[3].metric(
            "Open exceptions", sum(item["status"] == "OPEN" for item in exceptions)
        )
        st.write(f'**Subject:** {selected_case["subject_name"]}')
        st.write(f'**Owner:** {selected_case["owner_name"]}')
        st.write(f'**Effective date:** {selected_case["effective_date"]}')
        st.write(f'**Workflow:** {workflow_label_for_case(selected_case)}')

    with st.container(border=True):
        st.subheader("Closure readiness")
        with st.container(horizontal=True):
            st.metric(
                "Open tasks",
                len(closure_readiness["open_tasks"]),
                border=True,
            )
            st.metric(
                "Outstanding approvals",
                len(closure_readiness["outstanding_approvals"])
                + len(closure_readiness["pending_lifecycle_approvals"]),
                border=True,
            )
            st.metric(
                "Incomplete required controls",
                len(closure_readiness["incomplete_lifecycle_items"]),
                border=True,
            )
            st.metric(
                (
                    "Open blocking exceptions"
                    if selected_case["case_type"] == "CAPACITY_COMPLIANCE"
                    else "Open critical exceptions"
                ),
                len(closure_readiness["critical_exceptions"])
                + (
                    len(closure_readiness["other_open_exceptions"])
                    if selected_case["case_type"] == "CAPACITY_COMPLIANCE"
                    else 0
                ),
                border=True,
            )
        if closure_readiness["eligible"]:
            st.success(
                "Ready for human decision: all deterministic closure requirements pass."
            )
        elif selected_case["status"] == "CLOSED":
            st.info("This case is already closed. No further closure action is needed.")
        else:
            blocker_count = len(closure_readiness["blockers"])
            st.warning(
                f"Not ready to close: {blocker_count} blocking item(s) require human action."
            )
            for blocker in closure_readiness["blockers"]:
                st.write(f"- {blocker['message']}")
        if (
            closure_readiness["other_open_exceptions"]
            and selected_case["case_type"] != "CAPACITY_COMPLIANCE"
        ):
            st.info(
                f"{len(closure_readiness['other_open_exceptions'])} non-critical open "
                "exception(s) remain visible but do not independently block closure."
            )

        blocker_areas = list(
            dict.fromkeys(
                item["area"]
                for item in closure_readiness["blockers"]
                if item["area"] != "Case controls"
            )
        )
        with st.container(horizontal=True):
            for area in blocker_areas:
                if st.button(
                    f"Open {area.casefold()}",
                    icon=":material/arrow_forward:",
                    key=f"open_closure_blocker_{selected_case_id}_{area}",
                ):
                    st.session_state[
                        f'case_action_area_{selected_case["case_type"]}'
                    ] = area
                    st.rerun()
            if selected_case["status"] != "CLOSED" and st.button(
                (
                    "Ask agent to recommend closure"
                    if closure_readiness["eligible"]
                    else "Ask agent to review blockers"
                ),
                icon=":material/search_insights:",
                key=f"agent_closure_review_{selected_case_id}",
            ):
                st.session_state["agent_request_prefill"] = (
                    f"Investigate whether fictional case {selected_case_id} is ready to "
                    "close. Check every deterministic closure requirement. Recommend closure "
                    "only if every requirement passes; otherwise explain each blocker."
                )
                st.switch_page("app_pages/operations_agent.py")

    case_areas = ["Case controls"]
    if selected_case["case_type"] == "EMPLOYEE_LIFECYCLE":
        case_areas.append("Lifecycle controls")
    if selected_case["case_type"] == "CAPACITY_COMPLIANCE":
        case_areas.append("Workforce compliance evidence")
    case_areas.extend(("Tasks", "Approvals", "Exceptions", "Notes and history"))
    action_area = st.segmented_control(
        "Case area",
        options=case_areas,
        default="Case controls",
        key=f'case_action_area_{selected_case["case_type"]}',
    )

    if action_area == "Case controls":
        st.subheader("Case controls")
        status_container, owner_container = st.columns(2)
        with status_container:
            allowed_statuses = tuple(
                status
                for status in CASE_STATUSES
                if status != "CLOSED"
                or closure_readiness["eligible"]
                or selected_case["status"] == "CLOSED"
            )
            if (
                selected_case["status"] != "CLOSED"
                and not closure_readiness["eligible"]
            ):
                st.caption(
                    "Closed becomes available after every item in Closure readiness passes."
                )
            with st.form("change_case_status_form"):
                new_status = st.selectbox(
                    "New case status",
                    options=allowed_statuses,
                    index=allowed_statuses.index(selected_case["status"]),
                    format_func=humanize,
                )
                closure_confirmed = False
                if (
                    "CLOSED" in allowed_statuses
                    and selected_case["status"] != "CLOSED"
                ):
                    closure_confirmed = st.checkbox(
                        "I reviewed the closure-readiness evidence and explicitly approve "
                        "closing this case."
                    )
                change_status_submitted = st.form_submit_button(
                    "Update status", icon=":material/sync:"
                )
            if change_status_submitted:
                if new_status == "CLOSED" and not closure_confirmed:
                    st.error(
                        "Confirm the closure statement before closing the case."
                    )
                else:
                    try:
                        with connect() as database:
                            change_case_status(
                                database,
                                case_id=selected_case_id,
                                new_status=new_status,
                                actor_id=actor_id,
                            )
                        set_flash(f"{selected_case_id} status changed to {humanize(new_status)}.")
                        st.rerun()
                    except ValidationError as error:
                        st.error(str(error))

        with owner_container:
            current_owner_index = next(
                (
                    index
                    for index, person_id in enumerate(owner_labels)
                    if person_id == selected_case["owner_id"]
                ),
                0,
            )
            with st.form("reassign_case_form"):
                new_owner_id = st.selectbox(
                    "New case owner",
                    options=list(owner_labels),
                    index=current_owner_index,
                    format_func=owner_labels.get,
                )
                reassign_submitted = st.form_submit_button(
                    "Reassign case", icon=":material/person_edit:"
                )
            if reassign_submitted:
                try:
                    with connect() as database:
                        reassign_case(
                            database,
                            case_id=selected_case_id,
                            owner_id=new_owner_id,
                            actor_id=actor_id,
                        )
                    set_flash(f"{selected_case_id} was reassigned.")
                    st.rerun()
                except ValidationError as error:
                    st.error(str(error))

    elif action_area == "Lifecycle controls":
        as_of = st.date_input(
            "Lifecycle control date",
            value=date.today(),
            key="case_lifecycle_as_of",
            help="SLA states, control findings and fictional avoidable cost use this date.",
        )
        render_lifecycle_case_panel(
            case_id=selected_case_id, actor_id=actor_id, as_of=as_of
        )

    elif action_area == "Workforce compliance evidence":
        render_capacity_case_panel(case_id=selected_case_id)

    elif action_area == "Tasks":
        st.subheader("Tasks")
        if tasks:
            st.dataframe(pd.DataFrame(tasks), hide_index=True, width="stretch")
        else:
            st.info("This case has no tasks yet.")

        with st.form("add_task_form", clear_on_submit=True):
            task_title = st.text_input("Task title")
            task_owner = st.selectbox(
                "Task owner", options=list(owner_labels), format_func=owner_labels.get
            )
            task_due_date = st.date_input(
                "Task deadline", value=date.today() + timedelta(days=5)
            )
            add_task_submitted = st.form_submit_button(
                "Add task", icon=":material/add_task:"
            )
        if add_task_submitted:
            try:
                with connect() as database:
                    task_id = add_task(
                        database,
                        case_id=selected_case_id,
                        title=task_title,
                        owner_id=task_owner,
                        due_date=task_due_date,
                        actor_id=actor_id,
                    )
                set_flash(f"Task {task_id} was added to {selected_case_id}.")
                st.rerun()
            except ValidationError as error:
                st.error(str(error))

        if tasks:
            task_options = {task["task_id"]: f'{task["task_id"]} — {task["title"]}' for task in tasks}
            with st.form("change_task_status_form"):
                selected_task_id = st.selectbox(
                    "Task to update", options=list(task_options), format_func=task_options.get
                )
                task_status = st.selectbox(
                    "New task status", options=TASK_STATUSES, format_func=humanize
                )
                update_task_submitted = st.form_submit_button(
                    "Update task", icon=":material/task_alt:"
                )
            if update_task_submitted:
                try:
                    with connect() as database:
                        change_task_status(
                            database,
                            task_id=selected_task_id,
                            new_status=task_status,
                            actor_id=actor_id,
                        )
                    set_flash(f"Task {selected_task_id} was updated.")
                    st.rerun()
                except ValidationError as error:
                    st.error(str(error))

    elif action_area == "Approvals":
        st.subheader("Human approvals")
        if approvals:
            approval_display = pd.DataFrame(approvals).drop(columns=["approver_id"], errors="ignore")
            st.dataframe(approval_display, hide_index=True, width="stretch")
        else:
            st.info("This case has no approval requests yet.")

        with st.form("request_approval_form", clear_on_submit=True):
            approval_summary = st.text_area(
                "Approval request",
                placeholder="Describe exactly what the fictional approver should review.",
            )
            approver_id = st.selectbox(
                "Assigned approver",
                options=list(approver_labels),
                format_func=approver_labels.get,
            )
            request_submitted = st.form_submit_button(
                "Request approval", icon=":material/approval:"
            )
        if request_submitted:
            try:
                with connect() as database:
                    approval_id = request_approval(
                        database,
                        case_id=selected_case_id,
                        summary=approval_summary,
                        approver_id=approver_id,
                        actor_id=actor_id,
                    )
                set_flash(f"Approval {approval_id} was assigned for human review.")
                st.rerun()
            except ValidationError as error:
                st.error(str(error))

        pending_approvals = [item for item in approvals if item["decision"] == "PENDING"]
        if pending_approvals:
            pending_labels = {
                item["approval_id"]: f'{item["approval_id"]} — {item["summary"]}'
                for item in pending_approvals
            }
            with st.form("decide_approval_form"):
                selected_approval_id = st.selectbox(
                    "Pending approval",
                    options=list(pending_labels),
                    format_func=pending_labels.get,
                )
                approval_decision = st.segmented_control(
                    "Human decision", options=("APPROVED", "REJECTED"), format_func=humanize
                )
                approval_comments = st.text_area(
                    "Decision comments",
                    help="A rejection must include an explanation.",
                )
                decide_submitted = st.form_submit_button(
                    "Record human decision", type="primary", icon=":material/gavel:"
                )
            if decide_submitted:
                if approval_decision is None:
                    st.error("Select Approved or Rejected before recording the decision.")
                else:
                    try:
                        with connect() as database:
                            decide_approval(
                                database,
                                approval_id=selected_approval_id,
                                decision=approval_decision,
                                comments=approval_comments,
                                actor_id=actor_id,
                            )
                        set_flash(f"Approval {selected_approval_id} was {humanize(approval_decision)}.")
                        st.rerun()
                    except ValidationError as error:
                        st.error(str(error))

    elif action_area == "Exceptions":
        st.subheader("Exceptions")
        if exceptions:
            st.dataframe(pd.DataFrame(exceptions), hide_index=True, width="stretch")
        else:
            st.info("This case has no exceptions yet.")

        with st.form("add_exception_form", clear_on_submit=True):
            exception_category = st.text_input(
                "Exception category", placeholder="Example: Missing approval"
            )
            exception_description = st.text_area("Exception description")
            exception_severity = st.selectbox(
                "Severity", options=RISK_LEVELS, format_func=humanize
            )
            exception_owner = st.selectbox(
                "Exception owner", options=list(owner_labels), format_func=owner_labels.get
            )
            exception_due_date = st.date_input(
                "Resolution deadline", value=date.today() + timedelta(days=3)
            )
            exception_submitted = st.form_submit_button(
                "Add exception", icon=":material/report_problem:"
            )
        if exception_submitted:
            try:
                with connect() as database:
                    exception_id = add_exception(
                        database,
                        case_id=selected_case_id,
                        category=exception_category,
                        description=exception_description,
                        severity=exception_severity,
                        owner_id=exception_owner,
                        due_date=exception_due_date,
                        actor_id=actor_id,
                    )
                set_flash(f"Exception {exception_id} was added to {selected_case_id}.")
                st.rerun()
            except ValidationError as error:
                st.error(str(error))

        open_exceptions = [item for item in exceptions if item["status"] == "OPEN"]
        if open_exceptions:
            open_labels = {
                item["exception_id"]: (
                    f'{item["exception_id"]} — {humanize(item["severity"])} — '
                    f'{item["category"]}'
                )
                for item in open_exceptions
            }
            with st.form("resolve_exception_form"):
                selected_exception_id = st.selectbox(
                    "Open exception",
                    options=list(open_labels),
                    format_func=open_labels.get,
                )
                resolution_note = st.text_area(
                    "Resolution explanation",
                    placeholder="Describe the evidence confirming resolution.",
                )
                resolve_submitted = st.form_submit_button(
                    "Resolve exception", type="primary", icon=":material/check_circle:"
                )
            if resolve_submitted:
                try:
                    with connect() as database:
                        resolve_exception(
                            database,
                            exception_id=selected_exception_id,
                            resolution_note=resolution_note,
                            actor_id=actor_id,
                        )
                    set_flash(f"Exception {selected_exception_id} was resolved.")
                    st.rerun()
                except ValidationError as error:
                    st.error(str(error))

    else:
        st.subheader("Notes and audit history")
        st.write(
            "Investigation notes provide working context. Audit history is append-only "
            "evidence of important actions and cannot be edited here."
        )
        with st.form("add_case_note_form", clear_on_submit=True):
            note_text = st.text_area(
                "Investigation note",
                max_chars=2_000,
                placeholder="Record verified context, follow-up, or evidence for this fictional case.",
            )
            note_submitted = st.form_submit_button(
                "Add investigation note", icon=":material/note_add:"
            )
        if note_submitted:
            try:
                with connect() as database:
                    note_id = add_case_note(
                        database,
                        case_id=selected_case_id,
                        note=note_text,
                        actor_id=actor_id,
                    )
                set_flash(f"Investigation note {note_id} was added to {selected_case_id}.")
                st.rerun()
            except ValidationError as error:
                st.error(str(error))

        st.markdown("**Investigation notes**")
        if notes:
            st.dataframe(
                pd.DataFrame(notes),
                column_config={
                    "note_id": "Note ID",
                    "note": st.column_config.TextColumn("Note", pinned=True),
                    "author_id": None,
                    "author_name": "Author",
                    "created_at": "Recorded at (UTC)",
                },
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("This case has no investigation notes yet.")

        st.markdown("**Append-only audit history**")
        if audit_events:
            st.dataframe(
                pd.DataFrame(audit_events),
                column_config={
                    "audit_id": "Audit ID",
                    "case_id": None,
                    "entity_type": "Record type",
                    "entity_id": "Record ID",
                    "action": st.column_config.TextColumn("Action", pinned=True),
                    "actor_id": "Actor",
                    "details": "Recorded details",
                    "occurred_at": "Occurred at (UTC)",
                },
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("No audit events are attached to this case.")
