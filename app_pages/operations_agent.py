"""Human-supervised investigation mode in the unified AI workspace."""

import json
from datetime import date

import pandas as pd
import streamlit as st
from pydantic import ValidationError as PydanticValidationError

from opsguard.agent_service import (
    AgentConclusion,
    AgentServiceError,
    OfflineDemoAgentProvider,
    GroqAgentProvider,
    OpenAIAgentProvider,
    RecommendedAction,
    list_agent_activity,
    list_agent_tool_calls,
    load_agent_run,
    review_agent_run,
    run_agent_investigation,
)
from opsguard.ai_service import AIServiceError
from opsguard.case_service import ValidationError, list_people
from opsguard.config import get_agent_configuration
from opsguard.database import connect
from opsguard.ui.helpers import humanize, person_labels, set_flash, show_flash


def _local_settings() -> dict[str, str]:
    try:
        local_secrets = dict(st.secrets)
    except (FileNotFoundError, KeyError):
        local_secrets = {}
    return get_agent_configuration(local_secrets)


def _provider(mode: str, settings: dict[str, str]):
    if mode == "Offline demonstration":
        return OfflineDemoAgentProvider()
    if mode == "Groq API":
        return GroqAgentProvider(
            api_key=settings["groq_api_key"], model=settings["groq_model"]
        )
    return OpenAIAgentProvider(
        api_key=settings["openai_api_key"], model=settings["openai_model"]
    )


def _show_conclusion(conclusion: AgentConclusion) -> None:
    st.subheader("Investigation conclusion")
    st.write(conclusion.executive_summary)
    st.badge(f"Assessed risk: {humanize(conclusion.risk_level)}")

    with st.container(border=True):
        st.markdown("**Findings**")
        for finding in conclusion.findings:
            st.write(f"- {finding}")
        st.markdown("**Evidence used**")
        for evidence in conclusion.evidence_used:
            st.write(f"- {evidence}")
        if conclusion.missing_evidence:
            st.markdown("**Missing evidence**")
            for item in conclusion.missing_evidence:
                st.write(f"- {item}")
        st.caption(conclusion.confidence_note)

    action = conclusion.recommended_action
    with st.container(border=True):
        action_labels = {
            "CREATE_CASE": "Create a case",
            "ADD_TASK": "Add a task",
            "ADD_EXCEPTION": "Add an exception",
            "ADD_NOTE": "Add an investigation note",
            "CLOSE_CASE": "Recommend case closure",
            "NO_ACTION": "No operational action",
        }
        st.markdown(f"**Recommended action: {action_labels[action.action_type]}**")
        st.markdown(f"**Reason:** {action.reason}")
        if action.case_id:
            st.markdown(f"**Case:** `{action.case_id}`")
        if action.case_type:
            st.markdown(f"**Case type:** {humanize(action.case_type)}")
        if action.title:
            st.markdown(f"**Title:** {action.title}")
        if action.subject_person_id:
            st.markdown(f"**Subject:** `{action.subject_person_id}`")
        if action.owner_id:
            st.markdown(f"**Owner:** `{action.owner_id}`")
        if action.risk_level:
            st.markdown(f"**Risk or severity:** {humanize(action.risk_level)}")
        if action.due_date:
            st.markdown(f"**Effective date or deadline:** {action.due_date.strftime('%d %B %Y')}")
        if action.category:
            st.markdown(f"**Category:** {action.category}")
        if action.description:
            st.markdown("**Proposed description:**")
            st.write(action.description)
        if action.note:
            st.markdown("**Proposed note:**")
            st.write(action.note)
        effects = {
            "CREATE_CASE": "Creates one Open case for normal processing.",
            "ADD_TASK": "Creates one Pending task on the selected case.",
            "ADD_EXCEPTION": "Creates one Open exception on the selected case.",
            "ADD_NOTE": "Creates one investigation note on the selected case.",
            "CLOSE_CASE": (
                "Rechecks every closure requirement, then changes the case to Closed "
                "only after explicit human approval."
            ),
            "NO_ACTION": "Makes no operational change.",
        }
        st.markdown(f"**Effect if approved:** {effects[action.action_type]}")
        st.caption(
            "This is a proposal only. It has not changed a case, task, exception, note, "
            "approval, status or audit record."
        )


st.header("AI workspace — investigate records")
st.write(
    "Ask the agent to investigate a fictional case, employee, deadline, approval gap, "
    "lifecycle control or timecard discrepancy. It chooses read-only tools, observes the "
    "results and returns one evidence-linked recommendation for human review."
)
st.warning(
    "Human control: the agent cannot approve, reject, close, resolve, send messages or alter "
    "audit history. A person must explicitly approve its one limited proposed write."
)
show_flash()

case_handoff = st.session_state.get("agent_case_handoff")
if case_handoff:
    with st.container(border=True):
        st.subheader("Human-approved case action completed")
        st.write(case_handoff["message"])
        with st.container(horizontal=True):
            if st.button(
                "Open the case record",
                type="primary",
                icon=":material/folder_open:",
                key="open_agent_case_handoff",
            ):
                st.session_state["selected_case_id"] = case_handoff["case_id"]
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                st.session_state.pop("agent_case_handoff", None)
                st.switch_page("app_pages/case_workspace.py")
            if st.button(
                "Dismiss",
                icon=":material/close:",
                key="dismiss_agent_case_handoff",
            ):
                st.session_state.pop("agent_case_handoff", None)
                st.rerun()

settings = _local_settings()
with connect() as database:
    people = list_people(database)
    operations_people = list_people(database, roles=("OPERATIONS",))
    activity = list_agent_activity(database)
labels = person_labels(people)
operations_labels = person_labels(operations_people)

with st.container(border=True):
    st.subheader("Agent mode")
    mode = st.segmented_control(
        "Investigation provider",
        ("Offline demonstration", "Groq API", "OpenAI API"),
        default="Offline demonstration",
        help=(
            "Offline demonstration is free and deterministic. Groq provides free-tier "
            "hosted model access. OpenAI API is optional and billed separately from ChatGPT."
        ),
    )
    if mode == "Offline demonstration":
        st.info(
            "Ready: free scripted demonstration. It uses live PeopleOps Assurance Lab records and the same "
            "tool trace and approval controls, but no language model."
        )
    elif mode == "Groq API" and settings["groq_api_key"]:
        st.success(f"Groq API is configured. Model: {settings['groq_model']}")
    elif mode == "Groq API":
        st.info(
            "Groq's free-tier API is not configured. Add GROQ_API_KEY to local secrets; "
            "the key is never saved in the PeopleOps Assurance Lab database."
        )
    elif settings["openai_api_key"]:
        st.success(f"OpenAI API is configured. Model: {settings['openai_model']}")
    else:
        st.info(
            "OpenAI API is optional and not configured. Use Offline demonstration or the "
            "free-tier Groq API, or add OPENAI_API_KEY to local secrets."
        )

st.subheader("1. Request an investigation")
if "agent_request_prefill" in st.session_state:
    st.session_state["agent_request_text"] = st.session_state.pop(
        "agent_request_prefill"
    )
with st.form("agent_investigation_form"):
    requester_id = st.selectbox(
        "Requesting analyst", options=list(labels), format_func=labels.get
    )
    request_text = st.text_area(
        "Investigation request",
        key="agent_request_text",
        height=150,
        max_chars=5_000,
        placeholder=(
            "Example: Investigate fictional case CASE-0024. Check deadlines, approval "
            "evidence and audit history, then recommend the safest next action."
        ),
    )
    synthetic_confirmed = st.checkbox(
        "I confirm this request contains synthetic data only and no real personal information."
    )
    start = st.form_submit_button(
        "Run bounded investigation",
        type="primary",
        icon=":material/search_insights:",
        disabled=(
            mode == "Groq API" and not bool(settings["groq_api_key"])
        )
        or (mode == "OpenAI API" and not bool(settings["openai_api_key"])),
    )

if start:
    try:
        selected_provider = _provider(mode, settings)
        with st.spinner("The agent is selecting read-only tools and checking evidence…"):
            with connect() as database:
                run_id, conclusion = run_agent_investigation(
                    database,
                    request_text=request_text,
                    requested_by=requester_id,
                    synthetic_confirmed=synthetic_confirmed,
                    provider=selected_provider,
                )
        st.session_state["agent_run_id"] = run_id
        st.session_state["agent_conclusion"] = conclusion.model_dump(mode="json")
        st.success(
            f"Investigation {run_id} completed. No recommendation has been applied."
        )
    except (ValidationError, AgentServiceError, AIServiceError) as error:
        st.error(str(error))

unreviewed = [row["run_id"] for row in activity if row["status"] == "COMPLETED" and not row["decision"]]
if unreviewed:
    with st.expander("Continue a saved investigation"):
        saved_run = st.selectbox("Unreviewed investigation", unreviewed)
        if st.button("Open investigation", icon=":material/folder_open:"):
            with connect() as database:
                saved_conclusion = load_agent_run(database, saved_run)
            st.session_state["agent_run_id"] = saved_run
            st.session_state["agent_conclusion"] = saved_conclusion.model_dump(mode="json")
            st.rerun()

stored = st.session_state.get("agent_conclusion")
stored_run_id = st.session_state.get("agent_run_id")
if stored and stored_run_id:
    conclusion = AgentConclusion.model_validate(stored)
    _show_conclusion(conclusion)

    with connect() as database:
        trace = list_agent_tool_calls(database, stored_run_id)
    with st.expander(f"Evidence trace — {len(trace)} tool call(s)"):
        st.caption(
            "Every selected tool, input and observation is retained. Cached means the agent "
            "repeated an identical request and PeopleOps Assurance Lab reused the first result."
        )
        for call in trace:
            st.markdown(
                f"**{call['sequence_number']}. {humanize(call['tool_name'])} — {humanize(call['status'])}**"
            )
            st.write("Inputs")
            st.json(json.loads(call["arguments_json"]))
            st.write("Observation")
            st.json(json.loads(call["result_json"]))

    st.subheader("2. Human decision")
    action = conclusion.recommended_action
    with st.form("agent_review_form"):
        st.markdown("**Review and edit the proposed action**")
        st.caption(
            "Your approved version is stored separately from the agent's original proposal."
        )
        edited_values = action.model_dump()
        if action.action_type == "ADD_NOTE":
            edited_values["case_id"] = st.text_input(
                "Case ID", value=action.case_id or "", max_chars=40
            )
            edited_values["note"] = st.text_area(
                "Proposed note — editable",
                value=action.note or "",
                height=130,
                max_chars=2_000,
            )
        elif action.action_type == "ADD_TASK":
            edited_values["case_id"] = st.text_input(
                "Case ID", value=action.case_id or "", max_chars=40
            )
            edited_values["title"] = st.text_input(
                "Task title — editable", value=action.title or "", max_chars=160
            )
            owner_options = list(operations_labels)
            owner_index = owner_options.index(action.owner_id) if action.owner_id in owner_options else 0
            edited_values["owner_id"] = st.selectbox(
                "Task owner", owner_options, index=owner_index, format_func=operations_labels.get
            )
            edited_values["due_date"] = st.date_input(
                "Task deadline", value=action.due_date or date.today()
            )
        elif action.action_type == "ADD_EXCEPTION":
            edited_values["case_id"] = st.text_input(
                "Case ID", value=action.case_id or "", max_chars=40
            )
            edited_values["category"] = st.text_input(
                "Exception category — editable", value=action.category or "", max_chars=120
            )
            edited_values["description"] = st.text_area(
                "Exception description — editable",
                value=action.description or "",
                height=130,
                max_chars=2_000,
            )
            owner_options = list(operations_labels)
            owner_index = owner_options.index(action.owner_id) if action.owner_id in owner_options else 0
            edited_values["owner_id"] = st.selectbox(
                "Exception owner", owner_options, index=owner_index, format_func=operations_labels.get
            )
            risk_options = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
            edited_values["risk_level"] = st.selectbox(
                "Exception severity",
                risk_options,
                index=risk_options.index(action.risk_level or "LOW"),
                format_func=humanize,
            )
            edited_values["due_date"] = st.date_input(
                "Exception deadline", value=action.due_date or date.today()
            )
        elif action.action_type == "CREATE_CASE":
            edited_values["case_type"] = st.text_input(
                "Case type — editable", value=action.case_type or "", max_chars=80
            )
            edited_values["title"] = st.text_input(
                "Case title — editable", value=action.title or "", max_chars=160
            )
            subject_options = list(labels)
            subject_index = subject_options.index(action.subject_person_id) if action.subject_person_id in subject_options else 0
            edited_values["subject_person_id"] = st.selectbox(
                "Fictional subject", subject_options, index=subject_index, format_func=labels.get
            )
            owner_options = list(operations_labels)
            owner_index = owner_options.index(action.owner_id) if action.owner_id in owner_options else 0
            edited_values["owner_id"] = st.selectbox(
                "Case owner", owner_options, index=owner_index, format_func=operations_labels.get
            )
            risk_options = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
            edited_values["risk_level"] = st.selectbox(
                "Case risk",
                risk_options,
                index=risk_options.index(action.risk_level or "LOW"),
                format_func=humanize,
            )
            edited_values["due_date"] = st.date_input(
                "Effective date", value=action.due_date or date.today()
            )
        elif action.action_type == "CLOSE_CASE":
            edited_values["case_id"] = st.text_input(
                "Case to close", value=action.case_id or "", max_chars=40
            )
            st.info(
                "PeopleOps Assurance Lab will run the deterministic closure check again when you apply "
                "this recommendation. Any new task, approval, required control or critical "
                "exception will stop the status change."
            )
        reviewer_id = st.selectbox(
            "Reviewing analyst", options=list(labels), format_func=labels.get
        )
        if action.action_type == "NO_ACTION":
            st.info("The agent proposed no write. Record a rejection to close the review.")
            decision_options = ("REJECTED",)
        else:
            decision_options = ("REJECTED", "APPLIED")
        decision = st.segmented_control(
            "Human review decision",
            decision_options,
            default="REJECTED",
            format_func=lambda value: "Apply proposed action" if value == "APPLIED" else "Do not apply",
        )
        review_note = st.text_area(
            "Human review note",
            max_chars=1_000,
            placeholder="State what evidence you checked and why you accepted or rejected the action.",
        )
        confirmation_text = (
            f"I reviewed the evidence and explicitly approve closing {action.case_id}."
            if action.action_type == "CLOSE_CASE"
            else "I reviewed the evidence trace and understand exactly which single action will be recorded."
        )
        confirmed = st.checkbox(confirmation_text)
        record_decision = st.form_submit_button(
            "Record human decision", type="primary", icon=":material/fact_check:"
        )

    if record_decision:
        if not confirmed:
            st.error("Confirm the human-review statement before recording the decision.")
        else:
            try:
                reviewed_action = RecommendedAction.model_validate(edited_values)
                with connect() as database:
                    entity_type, entity_id = review_agent_run(
                        database,
                        run_id=stored_run_id,
                        reviewer_id=reviewer_id,
                        decision=decision,
                        review_note=review_note,
                        approved_action=reviewed_action if decision == "APPLIED" else None,
                    )
                del st.session_state["agent_run_id"]
                del st.session_state["agent_conclusion"]
                if entity_type == "CASE_STATUS" and entity_id:
                    message = (
                        f"Human approval recorded. {entity_id} passed the closure recheck "
                        "and is now Closed."
                    )
                    st.session_state["agent_case_handoff"] = {
                        "case_id": entity_id,
                        "message": message,
                    }
                elif entity_id:
                    message = (
                        f"Human approval recorded. {humanize(entity_type or '')} "
                        f"{entity_id} was created."
                    )
                else:
                    message = "Human rejection recorded. No operational record was changed."
                set_flash(message)
                st.rerun()
            except (ValidationError, PydanticValidationError) as error:
                st.error(str(error))

st.subheader("3. Investigation activity")
with connect() as database:
    activity = list_agent_activity(database)
if activity:
    st.dataframe(
        pd.DataFrame(activity),
        column_config={
            "run_id": "Investigation",
            "created_at": "Started at (UTC)",
            "provider": "Provider",
            "model": "Model",
            "status": "Result",
            "requested_by": "Requested by",
            "decision": "Human decision",
            "reviewer_id": "Reviewed by",
            "result_entity_type": "Applied record type",
            "result_entity_id": "Applied record",
            "reviewed_at": "Reviewed at (UTC)",
        },
        hide_index=True,
        width="stretch",
    )
else:
    st.info("No agent investigations have been recorded yet.")
