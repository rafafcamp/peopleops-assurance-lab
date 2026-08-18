"""Human-supervised case-drafting mode in the unified AI workspace."""

import pandas as pd
import streamlit as st
from pydantic import ValidationError as PydanticValidationError

from opsguard.ai_service import (
    AIServiceError,
    CASE_TYPES,
    VALIDATION_TOOLS,
    CaseProposal,
    ExistingCaseRequestError,
    OfflineDemoProposalProvider,
    GroqProposalProvider,
    OpenAIProposalProvider,
    generate_proposal,
    list_ai_activity,
    load_proposal,
    resolve_review_missing_information,
    review_proposal,
    validate_proposal,
)
from opsguard.case_service import ValidationError, list_people
from opsguard.config import get_agent_configuration, get_ai_configuration
from opsguard.database import connect
from opsguard.synthetic_data import FICTIONAL_LOCATIONS, FICTIONAL_TEAMS
from opsguard.ui.helpers import humanize, person_labels, set_flash, show_flash
from opsguard.workflow_labels import case_workflow_label


def _configuration() -> dict[str, str]:
    """Read provider settings without displaying credentials."""
    try:
        local_secrets = dict(st.secrets)
    except (FileNotFoundError, KeyError):
        local_secrets = {}
    api_key, draft_model = get_ai_configuration(local_secrets)
    settings = get_agent_configuration(local_secrets)
    settings["openai_api_key"] = api_key
    settings["openai_model"] = draft_model
    return settings


def _provider(mode: str, settings: dict[str, str]):
    if mode == "Offline demonstration":
        return OfflineDemoProposalProvider()
    if mode == "Groq API":
        return GroqProposalProvider(
            api_key=settings["groq_api_key"], model=settings["groq_model"]
        )
    return OpenAIProposalProvider(
        api_key=settings["openai_api_key"], model=settings["openai_model"]
    )


def _lines(value: str) -> list[str]:
    return [line.strip().removeprefix("- ") for line in value.splitlines() if line.strip()]


def _store_existing_route(error: ExistingCaseRequestError) -> None:
    st.session_state["ai_existing_case_route"] = {
        "case_id": error.route.case_id,
        "case_title": error.route.case_title,
        "case_status": error.route.case_status,
        "workflow_label": error.route.workflow_label,
        "subject_person_id": error.route.subject_person_id,
        "subject_name": error.route.subject_name,
        "action": error.route.action,
    }
    st.session_state.pop("ai_review_request_id", None)
    st.session_state.pop("ai_review_proposal", None)


st.header("AI workspace — create a case proposal")
st.write(
    "Turn a fictional operational request into a structured case proposal, risk explanation, "
    "resolution plan, escalation draft, and management summary. Nothing is approved, sent, "
    "closed, or added to a case until a person reviews and confirms it."
)
st.info(
    "Use this page to propose a new case. It does not inspect an existing case or return "
    "its pending controls; use Investigate records for that job."
)
if st.button("Investigate existing records instead", icon=":material/search:"):
    st.switch_page("app_pages/operations_agent.py")
st.warning(
    "Human control: use synthetic data only. Verify every proposed field and statement. "
    "The AI may be wrong and cannot make a final control decision."
)
show_flash()

creation_handoff = st.session_state.get("case_creation_handoff")
if creation_handoff:
    with st.container(border=True):
        st.subheader("Proposal accepted — continue managing the case")
        st.write(
            f"**{creation_handoff['case_id']} — {creation_handoff['title']}** is now Open. "
            "Creating it was the first step; its controls and closure readiness are managed "
            "in the Case workspace."
        )
        with st.container(horizontal=True):
            if st.button(
                "Open and manage this case",
                type="primary",
                icon=":material/arrow_forward:",
                key="open_ai_created_case_handoff",
            ):
                st.session_state["selected_case_id"] = creation_handoff["case_id"]
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                st.session_state.pop("case_creation_handoff", None)
                st.switch_page("app_pages/case_workspace.py")
            if st.button(
                "Dismiss",
                icon=":material/close:",
                key="dismiss_ai_created_case_handoff",
            ):
                st.session_state.pop("case_creation_handoff", None)
                st.rerun()

with connect() as database:
    all_people = list_people(database)
    managers = list_people(database, roles=("MANAGER",))
    operations_people = list_people(database, roles=("OPERATIONS",))
    activity = list_ai_activity(database)

all_labels = person_labels(all_people)
operations_labels = person_labels(operations_people)
manager_labels = person_labels(managers)
settings = _configuration()

with st.container(border=True):
    st.subheader("Drafting mode")
    mode = st.segmented_control(
        "Draft provider",
        ("Offline demonstration", "Groq API", "OpenAI API"),
        default="Offline demonstration",
        help=(
            "Offline demonstration is free and deterministic. Groq provides free-tier "
            "hosted model access. OpenAI API is optional and billed separately from ChatGPT."
        ),
    )
    if mode == "Offline demonstration":
        st.info(
            "Ready: free deterministic drafting. It identifies fictional IDs, dates and "
            "workflow keywords, then prepares the same editable proposal without a language model."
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
    st.caption(
        "All modes create proposals only. Hosted providers receive only the fictional request "
        "and ID allow-list. Provider keys are never stored in the PeopleOps Assurance Lab database."
    )

st.subheader("1. Describe the fictional request")
with st.form("ai_request_form"):
    requester_id = st.selectbox(
        "Requesting analyst",
        options=list(operations_labels),
        format_func=operations_labels.get,
    )
    request_text = st.text_area(
        "Operational request",
        height=180,
        max_chars=5_000,
        placeholder=(
            "Example: Fictional employee EMP-006 is leaving on 2026-08-20. Review the "
            "offboarding controls, flag missing approval evidence, and propose an owner."
        ),
    )
    synthetic_confirmed = st.checkbox(
        "I confirm this request contains synthetic data only and no real personal information."
    )
    generate_clicked = st.form_submit_button(
        "Generate proposal for review",
        type="primary",
        icon=":material/auto_awesome:",
        disabled=(
            mode == "Groq API" and not bool(settings["groq_api_key"])
        )
        or (mode == "OpenAI API" and not bool(settings["openai_api_key"])),
    )

if generate_clicked:
    try:
        st.session_state.pop("ai_existing_case_route", None)
        provider = _provider(mode, settings)
        with st.spinner("Preparing a structured proposal…"):
            with connect() as database:
                request_id, proposal = generate_proposal(
                    database,
                    request_text=request_text,
                    requested_by=requester_id,
                    synthetic_confirmed=synthetic_confirmed,
                    provider=provider,
                )
        st.session_state["ai_review_request_id"] = request_id
        st.session_state["ai_review_proposal"] = proposal.model_dump(mode="json")
        st.success(
            f"Proposal {request_id} is ready. It has not created or changed any case."
        )
    except ExistingCaseRequestError as error:
        _store_existing_route(error)
    except (ValidationError, AIServiceError) as error:
        st.error(str(error))

existing_route = st.session_state.get("ai_existing_case_route")
if existing_route:
    with st.container(border=True):
        st.subheader("Existing case found — no duplicate proposal created")
        st.write(
            f"PeopleOps Assurance Lab matched **{existing_route['subject_name']}** to "
            f"**{existing_route['case_id']} — {existing_route['case_title']}**."
        )
        st.write(
            f"Workflow: **{existing_route['workflow_label']}** · Current status: "
            f"**{humanize(existing_route['case_status'])}**"
        )
        if existing_route["action"] == "CLOSE":
            st.info(
                "Closing is a controlled status change, not a new case. Review the four "
                "lifecycle controls and approval evidence first; PeopleOps Assurance Lab blocks closure "
                "while required items remain incomplete."
            )
        else:
            st.info(
                "This request concerns an existing record. Open it for a controlled update, "
                "or ask the investigation agent to inspect its evidence first."
            )
        route_col, investigate_col = st.columns(2)
        with route_col:
            if st.button(
                f"Open {existing_route['case_id']} in Case workspace",
                type="primary",
                icon=":material/folder_open:",
                key="open_routed_existing_case",
            ):
                st.session_state["selected_case_id"] = existing_route["case_id"]
                st.session_state["workspace_mode"] = "Manage cases"
                st.session_state["case_status_filter"] = []
                st.switch_page("app_pages/case_workspace.py")
        with investigate_col:
            if st.button(
                "Investigate its controls first",
                icon=":material/search_insights:",
                key="investigate_routed_existing_case",
            ):
                st.session_state["agent_request_prefill"] = (
                    f"Investigate fictional case {existing_route['case_id']} for "
                    f"{existing_route['subject_name']}. Check lifecycle controls, tasks, "
                    "approval evidence, exceptions, deadlines and audit history."
                )
                st.switch_page("app_pages/operations_agent.py")

pending_ids = [row["request_id"] for row in activity if row["status"] == "COMPLETED" and not row["decision"]]
if pending_ids:
    with st.expander("Continue a saved proposal"):
        selected_saved = st.selectbox("Unreviewed proposal", pending_ids)
        if st.button("Open saved proposal", icon=":material/folder_open:"):
            try:
                with connect() as database:
                    saved = load_proposal(database, selected_saved)
                st.session_state.pop("ai_existing_case_route", None)
                st.session_state["ai_review_request_id"] = selected_saved
                st.session_state["ai_review_proposal"] = saved.model_dump(mode="json")
                st.rerun()
            except ExistingCaseRequestError as error:
                _store_existing_route(error)
                st.rerun()

stored_proposal = st.session_state.get("ai_review_proposal")
stored_request_id = st.session_state.get("ai_review_request_id")
if stored_proposal and stored_request_id:
    original = CaseProposal.model_validate(stored_proposal)
    st.subheader("2. Review and edit the proposal")
    st.caption(
        f"Proposal {stored_request_id}. Editing is expected; the original AI output remains in the database."
    )
    default_subject_source = (
        "New fictional employee"
        if original.subject_strategy == "NEW_EMPLOYEE"
        else "Existing fictional person"
    )
    subject_source = st.segmented_control(
        "Case subject",
        ("Existing fictional person", "New fictional employee"),
        default=default_subject_source,
        key=f"ai_subject_source_{stored_request_id}",
        help=(
            "New fictional employee is for reviewed onboarding proposals only. It creates "
            "the synthetic person and four-control workflow together."
        ),
    )
    creating_new_employee = subject_source == "New fictional employee"
    with st.form("ai_review_form"):
        case_type = st.selectbox(
            "Case type", CASE_TYPES, index=CASE_TYPES.index(original.case_type), format_func=humanize
        )
        event_options = ["", "ONBOARDING", "OFFBOARDING"]
        event_default = (
            event_options.index(original.lifecycle_event_type)
            if original.lifecycle_event_type in event_options
            else 0
        )
        lifecycle_event_type = st.selectbox(
            "Lifecycle event type — required only for Employee Lifecycle",
            event_options,
            index=event_default,
            format_func=lambda value: "Not applicable / select one" if not value else humanize(value),
            help="Accepted lifecycle proposals create the full four-control workflow.",
        )
        title = st.text_input("Case title", value=original.title, max_chars=160)
        new_employee_name = ""
        new_manager_id = ""
        new_team = ""
        new_location = ""
        if creating_new_employee:
            subject_person_id = ""
            new_employee_name = st.text_input(
                "New fictional employee full name",
                value=original.new_employee_name or "",
                placeholder="Jane Smith",
                max_chars=120,
                help="Use a made-up first and last name only.",
            )
            manager_options = [""] + list(manager_labels)
            new_manager_id = st.selectbox(
                "New employee's fictional manager",
                manager_options,
                format_func=lambda value: (
                    "Select a fictional manager" if not value else manager_labels[value]
                ),
            )
            team_options = [""] + list(FICTIONAL_TEAMS)
            team_default = (
                team_options.index(original.new_employee_team)
                if original.new_employee_team in team_options
                else 0
            )
            new_team = st.selectbox(
                "New employee's fictional team",
                team_options,
                index=team_default,
                format_func=lambda value: "Select a fictional team" if not value else value,
            )
            location_options = [""] + list(FICTIONAL_LOCATIONS)
            location_default = (
                location_options.index(original.new_employee_location)
                if original.new_employee_location in location_options
                else 0
            )
            new_location = st.selectbox(
                "New employee's fictional location",
                location_options,
                index=location_default,
                format_func=lambda value: (
                    "Select a fictional location" if not value else value
                ),
            )
        else:
            subject_options = [""] + list(all_labels)
            subject_default = (
                subject_options.index(original.subject_person_id)
                if original.subject_person_id in subject_options
                else 0
            )
            subject_person_id = st.selectbox(
                "Fictional subject person",
                subject_options,
                index=subject_default,
                format_func=lambda value: "Select a fictional person" if not value else all_labels[value],
            )
        owner_options = [""] + list(operations_labels)
        owner_default = (
            owner_options.index(original.owner_id) if original.owner_id in owner_options else 0
        )
        owner_id = st.selectbox(
            "Fictional operations owner",
            owner_options,
            index=owner_default,
            format_func=lambda value: "Select an operations owner" if not value else operations_labels[value],
        )
        risk_options = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
        risk_level = st.selectbox(
            "Risk level", risk_options, index=risk_options.index(original.risk_level), format_func=humanize
        )
        effective_date = st.date_input(
            "Effective date",
            value=original.effective_date,
            help="Leave blank until the fictional start date, termination date, or deadline is known.",
        )
        st.caption(
            "Relative dates are normalized for review: onboarding and start timeframes use "
            "Monday; offboarding and deadline timeframes use Friday. Explicit weekdays are kept."
        )
        missing_information_text = st.text_area(
            "Missing information — one item per line",
            value="\n".join(original.missing_information),
            height=120,
            help=(
                "Delete an item after you resolve it in the fields above. Any item left "
                "here intentionally blocks acceptance."
            ),
        )
        validation_tools = st.multiselect(
            "Recommended deterministic checks",
            VALIDATION_TOOLS,
            default=original.recommended_validation_tools,
            format_func=humanize,
        )
        risks_text = st.text_area(
            "Detected risks — one item per line",
            value="\n".join(original.detected_risks),
            height=120,
        )
        steps_text = st.text_area(
            "Recommended resolution steps — one item per line",
            value="\n".join(original.recommended_resolution_steps),
            height=140,
        )
        escalation_draft = st.text_area(
            "Draft escalation message — review only; this cannot be sent",
            value=original.escalation_message_draft,
            height=160,
        )
        management_summary = st.text_area(
            "Draft management summary",
            value=original.management_summary,
            height=160,
        )
        assumptions_text = st.text_area(
            "Assumptions — one item per line",
            value="\n".join(original.assumptions),
            height=100,
        )
        st.divider()
        reviewer_id = st.selectbox(
            "Reviewing analyst",
            options=list(operations_labels),
            format_func=operations_labels.get,
        )
        decision = st.radio(
            "Human review decision",
            ("ACCEPTED", "EDITED", "REJECTED"),
            format_func=lambda value: {
                "ACCEPTED": "Accept without material changes",
                "EDITED": "Accept after my edits",
                "REJECTED": "Reject proposal",
            }[value],
        )
        review_note = st.text_area(
            "Human review note",
            placeholder="Explain what you verified, changed, or rejected.",
            max_chars=1_000,
        )
        confirmation = st.checkbox(
            "I reviewed the proposal and understand that acceptance creates one Open case. "
            "Employee Lifecycle cases also receive four standard controls."
        )
        submit_review = st.form_submit_button(
            "Record human decision",
            type="primary",
            icon=":material/fact_check:",
        )

    if submit_review:
        if not confirmation:
            st.error("Confirm the human-review statement before recording the decision.")
        else:
            try:
                cleaned_missing_information = resolve_review_missing_information(
                    _lines(missing_information_text),
                    subject_strategy=(
                        "NEW_EMPLOYEE" if creating_new_employee else "EXISTING_PERSON"
                    ),
                    subject_person_id=subject_person_id or None,
                    new_employee_name=new_employee_name or None,
                    new_manager_id=new_manager_id or None,
                    new_employee_team=new_team or None,
                    new_employee_location=new_location or None,
                    owner_id=owner_id or None,
                    effective_date=effective_date,
                    lifecycle_event_type=lifecycle_event_type or None,
                    case_type=case_type,
                )
                edited = CaseProposal(
                    case_type=case_type,
                    lifecycle_event_type=lifecycle_event_type or None,
                    subject_strategy=(
                        "NEW_EMPLOYEE" if creating_new_employee else "EXISTING_PERSON"
                    ),
                    new_employee_name=new_employee_name or None,
                    new_employee_team=new_team or None,
                    new_employee_location=new_location or None,
                    title=title,
                    subject_person_id=subject_person_id or None,
                    owner_id=owner_id or None,
                    risk_level=risk_level,
                    effective_date=effective_date,
                    missing_information=cleaned_missing_information,
                    recommended_validation_tools=validation_tools,
                    detected_risks=_lines(risks_text),
                    recommended_resolution_steps=_lines(steps_text),
                    escalation_message_draft=escalation_draft,
                    management_summary=management_summary,
                    assumptions=_lines(assumptions_text),
                )
                with connect() as database:
                    blockers = (
                        validate_proposal(
                            database,
                            edited,
                            allow_new_employee=creating_new_employee,
                        )
                        if decision != "REJECTED"
                        else []
                    )
                    if blockers:
                        raise ValidationError("Resolve these review items: " + "; ".join(blockers))
                    case_id = review_proposal(
                        database,
                        request_id=stored_request_id,
                        reviewer_id=reviewer_id,
                        decision=decision,
                        review_note=review_note,
                        proposal=None if decision == "REJECTED" else edited,
                        new_employee_details=(
                            {
                                "full_name": new_employee_name,
                                "manager_id": new_manager_id,
                                "team": new_team,
                                "location": new_location,
                            }
                            if decision != "REJECTED" and creating_new_employee
                            else None
                        ),
                    )
                del st.session_state["ai_review_request_id"]
                del st.session_state["ai_review_proposal"]
                if case_id:
                    st.session_state["case_creation_handoff"] = {
                        "case_id": case_id,
                        "title": edited.title,
                    }
                message = (
                    f"Human review recorded. {case_workflow_label(edited.case_type, lifecycle_event_type=edited.lifecycle_event_type)} case {case_id} was created for normal processing"
                    + (
                        " with four lifecycle controls."
                        if case_id and edited.case_type == "EMPLOYEE_LIFECYCLE"
                        else "."
                    )
                    if case_id
                    else "Human rejection recorded. No case was created."
                )
                set_flash(message)
                st.rerun()
            except (ValidationError, PydanticValidationError) as error:
                st.error(str(error))

st.subheader("3. AI activity and human decisions")
with connect() as database:
    activity = list_ai_activity(database)
if activity:
    st.dataframe(
        pd.DataFrame(activity),
        column_config={
            "request_id": "Proposal ID",
            "created_at": "Requested at (UTC)",
            "model": "Model",
            "status": "AI result",
            "requested_by": "Requested by",
            "decision": "Human decision",
            "reviewer_id": "Reviewed by",
            "applied_case_id": "Created case",
            "created_workflow": st.column_config.TextColumn("Created workflow", width="large"),
            "reviewed_at": "Reviewed at (UTC)",
        },
        hide_index=True,
        width="stretch",
    )
else:
    st.info("No AI requests have been recorded yet.")
