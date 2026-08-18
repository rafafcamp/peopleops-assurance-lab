"""Case-level lifecycle controls rendered inside the universal Case workspace."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from opsguard.case_service import ValidationError
from opsguard.database import connect
from opsguard.lifecycle_service import (
    evaluate_lifecycle_controls,
    lifecycle_summary,
    list_lifecycle_exceptions,
    list_lifecycle_items,
    record_item_approval,
    update_item_status,
)
from opsguard.ui.helpers import humanize, set_flash


def _escalation_label(level: int) -> str:
    return {
        0: "None",
        1: "Level 1 — owner attention",
        2: "Level 2 — manager escalation",
        3: "Level 3 — critical escalation",
    }.get(level, f"Level {level}")


def render_lifecycle_case_panel(
    *, case_id: str, actor_id: str, as_of: date
) -> None:
    """Render lifecycle-specific evidence and actions for one selected case."""
    with connect() as database:
        event = database.execute(
            "SELECT event_type FROM lifecycle_events WHERE case_id = ?", (case_id,)
        ).fetchone()
        items = list_lifecycle_items(database, case_id=case_id, as_of=as_of)
        summary = lifecycle_summary(database, case_id=case_id, as_of=as_of)
        exceptions = list_lifecycle_exceptions(database, case_id=case_id)

    st.subheader("Lifecycle controls")
    st.caption(
        "Specialist onboarding or offboarding evidence for this case. Generic tasks, "
        "exceptions, ownership, status, notes and history remain in the other case areas."
    )
    st.write(f"**Lifecycle event:** {humanize(event['event_type'])}")
    with st.container(horizontal=True):
        st.metric(
            "Required items complete",
            f'{summary["completed_items"]} of {summary["required_items"]}',
            border=True,
        )
        st.metric("Overdue items", summary["overdue_items"], border=True)
        st.metric("Open exceptions", summary["open_exceptions"], border=True)
        st.metric(
            "Potential avoidable cost",
            f'${summary["avoidable_cost"]:,.2f}',
            border=True,
        )

    view = st.segmented_control(
        "Lifecycle view",
        ("Control evidence", "Control findings", "Fictional costs"),
        default="Control evidence",
        key="case_lifecycle_view",
    )

    if view == "Control evidence":
        st.caption(
            "Each card controls exactly one item. For onboarding, Complete means provisioned. "
            "For offboarding, Complete means returned, removed, or cancelled."
        )
        for item in items:
            item_key = item["item_id"].lower().replace("-", "_")
            with st.container(border=True):
                st.markdown(
                    f'### {humanize(item["item_type"])} — {item["item_name"]}'
                )
                st.caption(f'Control item ID: {item["item_id"]}')
                with st.container(horizontal=True):
                    st.badge(f'Status: {humanize(item["status"])}')
                    st.badge(f'Approval: {humanize(item["approval_status"])}')
                    st.badge(f'SLA: {humanize(item["sla_state"])}')
                st.write(
                    f'**Deadline:** {item["due_date"]}  \n'
                    f'**Days overdue:** {item["days_overdue"]}  \n'
                    f'**Completed or removed on:** {item["completed_at"] or "Not recorded"}'
                )
                if item["requires_approval"]:
                    st.write(
                        "**Approval requirement:** Assigned fictional manager approval is "
                        "required before this item can be completed."
                    )
                else:
                    st.write("**Approval requirement:** No manager approval required.")

                with st.form(f"update_{item_key}_form"):
                    new_status = st.segmented_control(
                        f'New status for {item["item_name"]}',
                        ("PENDING", "COMPLETE"),
                        default=item["status"] if item["status"] in {"PENDING", "COMPLETE"} else "PENDING",
                        format_func=humanize,
                        key=f"{item_key}_status",
                    )
                    completion_date = st.date_input(
                        f'Completion or removal date for {item["item_name"]}',
                        value=(
                            date.fromisoformat(item["completed_at"])
                            if item["completed_at"]
                            else as_of
                        ),
                        key=f"{item_key}_completion_date",
                        help="This date is used only when the new status is Complete.",
                    )
                    update_submitted = st.form_submit_button(
                        f'Update {item["item_name"]}',
                        icon=":material/task_alt:",
                    )
                if update_submitted:
                    try:
                        with connect() as database:
                            update_item_status(
                                database,
                                item_id=item["item_id"],
                                new_status=new_status or item["status"],
                                completed_on=completion_date,
                                actor_id=actor_id,
                            )
                            evaluate_lifecycle_controls(
                                database,
                                case_id=case_id,
                                as_of=as_of,
                                actor_id=actor_id,
                            )
                        set_flash(
                            f'{item["item_name"]} ({item["item_id"]}) was updated independently and revalidated.'
                        )
                        st.rerun()
                    except ValidationError as error:
                        st.error(str(error))

                if item["requires_approval"] and item["approval_status"] == "PENDING":
                    with st.form(f"approve_{item_key}_form"):
                        decision = st.segmented_control(
                            f'Manager decision for {item["item_name"]}',
                            ("APPROVED", "REJECTED"),
                            format_func=humanize,
                            key=f"{item_key}_approval_decision",
                        )
                        approval_submitted = st.form_submit_button(
                            f'Record approval for {item["item_name"]}',
                            icon=":material/approval:",
                        )
                    if approval_submitted:
                        if decision is None:
                            st.error("Select Approved or Rejected.")
                        else:
                            try:
                                with connect() as database:
                                    record_item_approval(
                                        database,
                                        item_id=item["item_id"],
                                        decision=decision,
                                        actor_id=actor_id,
                                    )
                                set_flash(
                                    f'Manager decision recorded for {item["item_name"]} ({item["item_id"]}).'
                                )
                                st.rerun()
                            except ValidationError as error:
                                st.error(str(error))

    elif view == "Control findings":
        st.write(
            "Run deterministic controls after updating evidence. Repeated runs update the "
            "same finding instead of creating duplicates. Resolve findings in the case's "
            "Exceptions area after the underlying evidence is corrected."
        )
        if st.button(
            "Run lifecycle controls",
            type="primary",
            icon=":material/rule:",
            key="case_run_lifecycle_controls",
        ):
            try:
                with connect() as database:
                    result = evaluate_lifecycle_controls(
                        database, case_id=case_id, as_of=as_of, actor_id=actor_id
                    )
                set_flash(
                    "Control run complete: "
                    f'{result["created"]} created, {result["updated"]} updated, '
                    f'{result["resolved"]} resolved.'
                )
                st.rerun()
            except ValidationError as error:
                st.error(str(error))

        if exceptions:
            display = pd.DataFrame(
                [
                    {
                        **item,
                        "escalation": _escalation_label(item["escalation_level"]),
                    }
                    for item in exceptions
                ]
            ).drop(columns=["source_entity_id", "escalation_level"], errors="ignore")
            st.dataframe(
                display,
                column_order=(
                    "exception_id", "category", "description", "severity", "status",
                    "owner", "due_date", "escalation", "source_rule", "resolution_note",
                ),
                column_config={
                    "exception_id": "Exception ID",
                    "description": st.column_config.TextColumn("Control finding", pinned=True),
                    "due_date": st.column_config.DateColumn("Deadline"),
                    "source_rule": "Deterministic rule",
                    "resolution_note": "Resolution evidence",
                },
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("No lifecycle control findings are attached to this case.")

    else:
        with st.container(horizontal=True):
            st.metric("Configured one-time cost", f'${summary["one_time_cost"]:,.2f}', border=True)
            st.metric("Monthly subscription exposure", f'${summary["monthly_cost"]:,.2f}', border=True)
            st.metric("Potential avoidable cost", f'${summary["avoidable_cost"]:,.2f}', border=True)
        display = pd.DataFrame(
            [
                {
                    "item": item["item_name"],
                    "status": humanize(item["status"]),
                    "one_time_cost": item["one_time_cost"],
                    "monthly_cost": item["monthly_cost"],
                    "days_overdue": item["days_overdue"],
                    "avoidable_cost": item["avoidable_cost"],
                }
                for item in items
            ]
        )
        st.dataframe(
            display,
            column_config={
                "item": st.column_config.TextColumn("Control item", pinned=True),
                "one_time_cost": st.column_config.NumberColumn("One-time cost", format="$%.2f"),
                "monthly_cost": st.column_config.NumberColumn("Monthly cost", format="$%.2f"),
                "days_overdue": st.column_config.NumberColumn("Days overdue", format="%d"),
                "avoidable_cost": st.column_config.NumberColumn("Potential avoidable cost", format="$%.2f"),
            },
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "All costs are fictional. Potential avoidable cost estimates continued "
            "application and market-data charges after an overdue termination date."
        )
