"""Read-only audit history page."""

import json

import pandas as pd
import streamlit as st

from opsguard.audit_service import list_audit_events
from opsguard.case_service import list_cases
from opsguard.database import connect
from opsguard.ui.helpers import humanize
from opsguard.workflow_labels import case_reference_label


st.header("Audit history")
st.write(
    "This is the permanent history of important case actions. Audit events are read-only: "
    "the application can add new events but cannot edit or delete existing history."
)

with connect() as database:
    cases = list_cases(database)

case_labels = {"ALL": "All cases"}
case_labels.update({case["case_id"]: case_reference_label(case) for case in cases})
selected_case = st.selectbox(
    "Case filter", options=list(case_labels), format_func=case_labels.get
)
entity_types = st.pills(
    "Record types",
    options=(
        "CASE",
        "TASK",
        "APPROVAL",
        "EXCEPTION",
        "LIFECYCLE_EVENT",
        "LIFECYCLE_ITEM",
        "IMPORT_BATCH",
        "CAPACITY_RECONCILIATION",
        "CASE_NOTE",
        "CAPACITY_CORRECTION",
        "AI_REQUEST",
        "AI_REVIEW",
    ),
    format_func=humanize,
    selection_mode="multi",
)

with connect() as database:
    events = list_audit_events(
        database,
        case_id=None if selected_case == "ALL" else selected_case,
    )

if entity_types:
    events = [event for event in events if event["entity_type"] in entity_types]

for event in events:
    details = json.loads(event["details"])
    event["details"] = "; ".join(
        f"{humanize(str(key))}: {humanize(str(value))}"
        for key, value in details.items()
    ) or "No additional details"

st.metric("Matching audit events", len(events))
if events:
    audit_frame = pd.DataFrame(events)
    st.dataframe(
        audit_frame,
        column_order=(
            "audit_id",
            "occurred_at",
            "case_id",
            "workflow_label",
            "case_type",
            "entity_type",
            "entity_id",
            "action",
            "actor_id",
            "details",
        ),
        column_config={
            "audit_id": "Audit ID",
            "occurred_at": st.column_config.DatetimeColumn(
                "Occurred at (UTC)", format="YYYY-MM-DD HH:mm:ss"
            ),
            "case_id": "Case ID",
            "workflow_label": st.column_config.TextColumn("Workflow", width="large"),
            "case_type": "Case type",
            "entity_type": "Record type",
            "entity_id": "Record ID",
            "action": "Action",
            "actor_id": "Actor",
            "details": st.column_config.TextColumn("Details", width="large"),
        },
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Newest events appear first. Timestamps use UTC, a consistent international time standard."
    )
else:
    st.info("No audit events match the selected filters.")
