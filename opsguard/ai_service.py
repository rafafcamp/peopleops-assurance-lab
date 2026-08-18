"""Human-supervised AI proposals for fictional PeopleOps Assurance Lab requests."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError as PydanticValidationError

from opsguard.audit_service import record_audit_event, utc_now
from opsguard.case_service import ValidationError, create_case
from opsguard.groq_service import DEFAULT_GROQ_MODEL, GroqServiceError, groq_chat_completion
from opsguard.lifecycle_service import (
    create_fictional_employee_onboarding,
    create_lifecycle_case,
)
from opsguard.synthetic_data import FICTIONAL_LOCATIONS, FICTIONAL_TEAMS
from opsguard.workflow_labels import case_workflow_label


DEFAULT_AI_MODEL = "gpt-5.6-luna"
MAX_REQUEST_CHARACTERS = 5_000
CASE_TYPES = (
    "GENERAL_OPERATIONS",
    "EMPLOYEE_LIFECYCLE",
    "CAPACITY_COMPLIANCE",
    "COMPLIANCE_REVIEW",
    "DATA_QUALITY",
)
VALIDATION_TOOLS = (
    "fictional_person_lookup",
    "required_field_check",
    "deadline_check",
    "approval_evidence_check",
    "duplicate_case_check",
    "lifecycle_control_check",
    "capacity_reconciliation_check",
)
SUBJECT_STRATEGIES = ("EXISTING_PERSON", "NEW_EMPLOYEE")


class AIServiceError(RuntimeError):
    """A safe AI error suitable for display without exposing credentials."""


class AIRefusalError(AIServiceError):
    """The model declined to produce a proposal."""


@dataclass(frozen=True)
class ExistingCaseRoute:
    """A deterministic route from new-case drafting to an existing record."""

    case_id: str
    case_title: str
    case_status: str
    workflow_label: str
    subject_person_id: str
    subject_name: str
    action: Literal["CLOSE", "UPDATE", "INVESTIGATE"]


class ExistingCaseRequestError(AIServiceError):
    """Raised when a drafting request should operate on an existing case."""

    def __init__(self, route: ExistingCaseRoute) -> None:
        self.route = route
        super().__init__(
            f"This request refers to existing {route.case_id}, so PeopleOps Assurance Lab did not create "
            "a new-case proposal. Review the existing record instead."
        )


class CaseProposal(BaseModel):
    """Strict, reviewable output produced by the model."""

    model_config = ConfigDict(extra="forbid")

    case_type: Literal[
        "GENERAL_OPERATIONS",
        "EMPLOYEE_LIFECYCLE",
        "CAPACITY_COMPLIANCE",
        "COMPLIANCE_REVIEW",
        "DATA_QUALITY",
    ]
    lifecycle_event_type: Literal["ONBOARDING", "OFFBOARDING"] | None = None
    subject_strategy: Literal["EXISTING_PERSON", "NEW_EMPLOYEE"] = "EXISTING_PERSON"
    new_employee_name: str | None = Field(default=None, max_length=120)
    new_employee_team: str | None = Field(default=None, max_length=80)
    new_employee_location: str | None = Field(default=None, max_length=80)
    title: str = Field(min_length=3, max_length=160)
    subject_person_id: str | None = None
    owner_id: str | None = None
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    effective_date: date | None = None
    missing_information: list[str] = Field(max_length=12)
    recommended_validation_tools: list[
        Literal[
            "fictional_person_lookup",
            "required_field_check",
            "deadline_check",
            "approval_evidence_check",
            "duplicate_case_check",
            "lifecycle_control_check",
            "capacity_reconciliation_check",
        ]
    ] = Field(max_length=7)
    detected_risks: list[str] = Field(max_length=12)
    recommended_resolution_steps: list[str] = Field(max_length=12)
    escalation_message_draft: str = Field(max_length=2_000)
    management_summary: str = Field(max_length=2_000)
    assumptions: list[str] = Field(max_length=12)


_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
}


def _next_weekday(reference: date, weekday: int) -> date:
    days_ahead = (weekday - reference.weekday()) % 7
    return reference + timedelta(days=days_ahead or 7)


def resolve_request_date(
    request_text: str,
    *,
    lifecycle_event_type: str | None,
    reference_date: date | None = None,
) -> tuple[date | None, str | None]:
    """Resolve common relative dates to a predictable lifecycle business day."""
    reference = reference_date or date.today()
    for candidate in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", request_text):
        try:
            return date.fromisoformat(candidate), None
        except ValueError:
            continue

    lowered = request_text.casefold()
    weekday_names = {
        "monday": 0,
        "tuesday": 1,
        "wednesday": 2,
        "thursday": 3,
        "friday": 4,
    }
    explicit_weekday = re.search(
        r"\bnext\s+(monday|tuesday|wednesday|thursday|friday)\b", lowered
    )
    if explicit_weekday:
        label = explicit_weekday.group(1)
        resolved = _next_weekday(reference, weekday_names[label])
        return resolved, f"‘next {label.title()}’ was normalized to {resolved.isoformat()}."
    if re.search(r"\btomorrow\b", lowered):
        resolved = reference + timedelta(days=1)
        return resolved, f"‘tomorrow’ was normalized to {resolved.isoformat()}."

    week_match = re.search(
        r"\b(?:in\s+|next\s+)?(?P<count>\d+|one|two|three|four|five|six|seven|eight)\s+weeks?(?:\s+from\s+now)?\b",
        lowered,
    )
    if week_match:
        raw_count = week_match.group("count")
        week_count = int(raw_count) if raw_count.isdigit() else _NUMBER_WORDS[raw_count]
    elif re.search(r"\bnext\s+week\b", lowered):
        week_count = 1
    else:
        return None, None

    # Starts/onboarding use Monday; departures and operational deadlines use Friday.
    target_weekday = 0 if lifecycle_event_type == "ONBOARDING" else 4
    current_week_monday = reference - timedelta(days=reference.weekday())
    resolved = current_week_monday + timedelta(weeks=week_count, days=target_weekday)
    day_name = "Monday" if target_weekday == 0 else "Friday"
    return (
        resolved,
        f"The relative timeframe was normalized to {day_name}, {resolved.isoformat()}, for human review.",
    )


def extract_new_employee_details(request_text: str) -> dict[str, str | bool | None]:
    """Extract only explicit fictional new-hire details; never invent identifiers."""
    lowered = request_text.casefold()
    is_new_employee = bool(
        re.search(r"\bnew\s+(?:fictional\s+)?(?:employee|hire)\b", lowered)
        or re.search(r"\bnamed\s+.+?\b(?:joining|starting)\b", lowered)
    )
    name_match = re.search(
        r"\bnamed\s+([A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' -]{1,118}?)"
        r"(?=,\s*(?:joining|starting|based|located)|\s+(?:joining|starting|based|located)\b|[.;]|$)",
        request_text,
        flags=re.I,
    )

    def mentioned(options: tuple[str, ...]) -> str | None:
        return next((item for item in options if item.casefold() in lowered), None)

    return {
        "is_new_employee": is_new_employee,
        "name": name_match.group(1).strip() if name_match else None,
        "team": mentioned(FICTIONAL_TEAMS),
        "location": mentioned(FICTIONAL_LOCATIONS),
    }


def resolve_review_missing_information(
    items: list[str],
    *,
    subject_strategy: str,
    subject_person_id: str | None,
    new_employee_name: str | None,
    new_manager_id: str | None,
    new_employee_team: str | None,
    new_employee_location: str | None,
    owner_id: str | None,
    effective_date: date | None,
    lifecycle_event_type: str | None,
    case_type: str,
) -> list[str]:
    """Replace stale model field names with current, human-readable review blockers."""
    standard_markers = (
        "subject_person_id",
        "subject_strategy",
        "subject person",
        "fictional employee",
        "employee connected",
        "owner_id",
        "operations owner",
        "effective_date",
        "effective date",
        "start date",
        "termination date",
        "control deadline",
        "lifecycle_event_type",
        "onboarding or offboarding",
        "new employee's fictional manager",
        "new employee's fictional team",
        "new employee's fictional location",
        "new fictional employee full name",
        "new_employee_name",
        "new_employee_team",
        "new_employee_location",
        "new_manager_id",
        "manager_id",
    )
    remaining = [
        item.strip()
        for item in items
        if item.strip()
        and not any(marker in item.casefold() for marker in standard_markers)
    ]
    if subject_strategy == "NEW_EMPLOYEE":
        if not (new_employee_name or "").strip():
            remaining.append("Enter the new fictional employee's full name.")
        if not (new_manager_id or "").strip():
            remaining.append("Select the new employee's fictional manager.")
        if not (new_employee_team or "").strip():
            remaining.append("Select the new employee's fictional team.")
        if not (new_employee_location or "").strip():
            remaining.append("Select the new employee's fictional location.")
    elif not subject_person_id:
        remaining.append("Select the fictional employee connected to the request.")
    if not owner_id:
        remaining.append("Select a fictional operations owner during human review.")
    if effective_date is None:
        remaining.append("Confirm the effective date or control deadline.")
    if case_type == "EMPLOYEE_LIFECYCLE" and not lifecycle_event_type:
        remaining.append("Confirm whether this is onboarding or offboarding.")
    return list(dict.fromkeys(remaining))


def normalize_proposal_for_request(
    proposal: CaseProposal,
    request_text: str,
    *,
    reference_date: date | None = None,
) -> CaseProposal:
    """Apply deterministic subject and relative-date rules after any AI provider."""
    details = extract_new_employee_details(request_text)
    is_new_onboarding = bool(
        details["is_new_employee"]
        and proposal.case_type == "EMPLOYEE_LIFECYCLE"
        and proposal.lifecycle_event_type == "ONBOARDING"
    )
    strategy = "NEW_EMPLOYEE" if is_new_onboarding else "EXISTING_PERSON"
    employee_name = str(details["name"] or proposal.new_employee_name or "") or None
    employee_team = str(details["team"] or proposal.new_employee_team or "") or None
    employee_location = str(
        details["location"] or proposal.new_employee_location or ""
    ) or None
    resolved_date, date_assumption = resolve_request_date(
        request_text,
        lifecycle_event_type=proposal.lifecycle_event_type,
        reference_date=reference_date,
    )
    effective_date = resolved_date or proposal.effective_date
    assumptions = list(proposal.assumptions)
    if is_new_onboarding:
        assumptions.append(
            "PeopleOps Assurance Lab recognized an explicit new fictional employee request; no existing person ID was selected."
        )
    if date_assumption:
        assumptions.append(date_assumption)
    assumptions = list(dict.fromkeys(assumptions))[:12]
    missing = resolve_review_missing_information(
        proposal.missing_information,
        subject_strategy=strategy,
        subject_person_id=None if is_new_onboarding else proposal.subject_person_id,
        new_employee_name=employee_name,
        new_manager_id=None,
        new_employee_team=employee_team,
        new_employee_location=employee_location,
        owner_id=proposal.owner_id,
        effective_date=effective_date,
        lifecycle_event_type=proposal.lifecycle_event_type,
        case_type=proposal.case_type,
    )
    return proposal.model_copy(
        update={
            "subject_strategy": strategy,
            "subject_person_id": None if is_new_onboarding else proposal.subject_person_id,
            "new_employee_name": employee_name if strategy == "NEW_EMPLOYEE" else None,
            "new_employee_team": employee_team if strategy == "NEW_EMPLOYEE" else None,
            "new_employee_location": employee_location if strategy == "NEW_EMPLOYEE" else None,
            "effective_date": effective_date,
            "missing_information": missing,
            "assumptions": assumptions,
        }
    )


def resolve_fictional_person_reference(
    connection: sqlite3.Connection, request_text: str
) -> sqlite3.Row | None:
    """Resolve an explicit fictional ID or unique full name from the request."""
    upper = request_text.upper()
    explicit_id = re.search(r"\b(?:EMP|OPS|MGR)-\d{3,}\b", upper)
    if explicit_id:
        return connection.execute(
            """SELECT person_id, full_name FROM people
               WHERE person_id = ? AND is_fictional = 1""",
            (explicit_id.group(0),),
        ).fetchone()

    lowered = request_text.casefold()
    matches = [
        row
        for row in connection.execute(
            """SELECT person_id, full_name FROM people
               WHERE is_fictional = 1 ORDER BY LENGTH(full_name) DESC, person_id"""
        ).fetchall()
        if str(row["full_name"]).casefold() in lowered
    ]
    return matches[0] if matches else None


def route_existing_case_request(
    connection: sqlite3.Connection, request_text: str
) -> ExistingCaseRoute | None:
    """Route clear read/update/closure intent away from new-case drafting."""
    lowered = request_text.casefold()
    case_match = re.search(r"\bCASE-\d{4,}\b", request_text.upper())
    record_terms = (
        r"case|status|control|task|approval|exception|request|workflow|event|"
        r"onboarding|offboarding|capacity|timecard|reported hours|discrepancy|reconciliation"
    )
    change_intent = re.search(
        rf"\b(close|reopen|resolve|update|change|reassign|complete)\b[^.]*\b({record_terms})s?\b"
        rf"|\b({record_terms})s?\b[^.]*\b(close|reopen|resolve|update|change|reassign|complete)\b",
        lowered,
    )
    new_case_intent = bool(
        re.search(r"\b(create|draft|open|start)\b[^.]*\b(new )?(case|proposal|workflow)\b", lowered)
    )
    read_intent = bool(
        case_match
        and re.search(r"\b(investigate|review|inspect|show|check|find|what|pending|overdue)\b", lowered)
    ) or bool(
        re.search(r"\b(pending|overdue|open)\b[^.]*\b(request|control|task|approval|exception)s?\b", lowered)
    ) or bool(
        re.search(
            r"\b(investigate|review|inspect|show|check|find)\b[^.]*\b(capacity|timecard|discrepancy|reconciliation|case)s?\b",
            lowered,
        )
    )
    if new_case_intent and not change_intent:
        return None
    if not change_intent and not read_intent:
        return None

    if case_match:
        case = connection.execute(
            """SELECT c.case_id, c.title, c.status, c.case_type, c.subject_person_id,
                      p.full_name AS subject_name, e.event_type AS lifecycle_event_type,
                      r.discrepancy_type
               FROM cases AS c
               JOIN people AS p ON p.person_id = c.subject_person_id
               LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
               LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
               WHERE c.case_id = ?""",
            (case_match.group(0),),
        ).fetchone()
    else:
        person = resolve_fictional_person_reference(connection, request_text)
        if person is None:
            return None
        lifecycle_preference = (
            "ONBOARDING" if "onboard" in lowered else "OFFBOARDING" if "offboard" in lowered else ""
        )
        case_type_preference = (
            "CAPACITY_COMPLIANCE"
            if re.search(r"\b(capacity|timecard|reported hours|discrepancy|reconciliation)\b", lowered)
            else "EMPLOYEE_LIFECYCLE"
            if re.search(r"\b(onboard|offboard|lifecycle)\b", lowered)
            else ""
        )
        case = connection.execute(
            """SELECT c.case_id, c.title, c.status, c.case_type, c.subject_person_id,
                      p.full_name AS subject_name, e.event_type AS lifecycle_event_type,
                      r.discrepancy_type
               FROM cases AS c
               JOIN people AS p ON p.person_id = c.subject_person_id
               LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
               LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
               WHERE c.subject_person_id = ?
                 AND (? = '' OR c.case_type = ?)
               ORDER BY CASE WHEN c.status != 'CLOSED' THEN 0 ELSE 1 END,
                        CASE WHEN c.case_type = ? THEN 0 ELSE 1 END,
                        CASE WHEN e.event_type = ? THEN 0 ELSE 1 END,
                        c.case_id DESC LIMIT 1""",
            (
                person["person_id"],
                case_type_preference,
                case_type_preference,
                case_type_preference,
                lifecycle_preference,
            ),
        ).fetchone()
    if case is None:
        return None

    action: Literal["CLOSE", "UPDATE", "INVESTIGATE"] = "INVESTIGATE"
    if re.search(r"\bclose\b", lowered):
        action = "CLOSE"
    elif change_intent:
        action = "UPDATE"
    return ExistingCaseRoute(
        case_id=str(case["case_id"]),
        case_title=str(case["title"]),
        case_status=str(case["status"]),
        workflow_label=case_workflow_label(
            str(case["case_type"]),
            lifecycle_event_type=case["lifecycle_event_type"],
            discrepancy_type=case["discrepancy_type"],
        ),
        subject_person_id=str(case["subject_person_id"]),
        subject_name=str(case["subject_name"]),
        action=action,
    )


def has_existing_case_intent(request_text: str) -> bool:
    """Return whether a request clearly asks to read or change an existing record."""
    lowered = request_text.casefold()
    if re.search(
        r"\b(create|draft|open|start)\b[^.]*\b(new )?(case|proposal|workflow)\b",
        lowered,
    ):
        return False
    record_terms = (
        r"case|status|control|task|approval|exception|request|workflow|event|"
        r"onboarding|offboarding|capacity|timecard|reported hours|discrepancy|reconciliation"
    )
    change_intent = re.search(
        rf"\b(close|reopen|resolve|update|change|reassign|complete)\b[^.]*\b({record_terms})s?\b"
        rf"|\b({record_terms})s?\b[^.]*\b(close|reopen|resolve|update|change|reassign|complete)\b",
        lowered,
    )
    case_match = re.search(r"\bCASE-\d{4,}\b", request_text.upper())
    read_intent = bool(
        case_match
        and re.search(r"\b(investigate|review|inspect|show|check|find|what|pending|overdue)\b", lowered)
    ) or bool(
        re.search(r"\b(pending|overdue|open)\b[^.]*\b(request|control|task|approval|exception)s?\b", lowered)
    ) or bool(
        re.search(
            r"\b(investigate|review|inspect|show|check|find)\b[^.]*\b(capacity|timecard|discrepancy|reconciliation|case)s?\b",
            lowered,
        )
    )
    return bool(change_intent or read_intent)


def reconcile_existing_subject(
    connection: sqlite3.Connection, proposal: CaseProposal, request_text: str
) -> CaseProposal:
    """Make hosted and offline drafts agree on explicitly named existing people."""
    if proposal.subject_strategy != "EXISTING_PERSON" or proposal.subject_person_id:
        return proposal
    person = resolve_fictional_person_reference(connection, request_text)
    if person is None:
        return proposal
    updated = proposal.model_copy(update={"subject_person_id": str(person["person_id"])})
    return updated.model_copy(
        update={
            "missing_information": resolve_review_missing_information(
                updated.missing_information,
                subject_strategy=updated.subject_strategy,
                subject_person_id=updated.subject_person_id,
                new_employee_name=None,
                new_manager_id=None,
                new_employee_team=None,
                new_employee_location=None,
                owner_id=updated.owner_id,
                effective_date=updated.effective_date,
                lifecycle_event_type=updated.lifecycle_event_type,
                case_type=updated.case_type,
            )
        }
    )


@dataclass(frozen=True)
class ProviderResult:
    proposal: CaseProposal
    response_id: str | None = None


class ProposalProvider(Protocol):
    model: str

    def propose(self, *, request_text: str, fictional_context: str) -> ProviderResult:
        """Return one structured proposal without changing application data."""


class OpenAIProposalProvider:
    """OpenAI Responses API adapter with structured output and no tool access."""

    def __init__(self, *, api_key: str, model: str = DEFAULT_AI_MODEL) -> None:
        if not api_key.strip():
            raise AIServiceError("The OpenAI API key is not configured.")
        from openai import OpenAI

        self.model = model
        self._client = OpenAI(api_key=api_key)

    def propose(self, *, request_text: str, fictional_context: str) -> ProviderResult:
        instructions = """You are the supervised proposal assistant inside PeopleOps Assurance Lab, a
fictional operations-control portfolio application. Convert the request into a cautious
case proposal. Never invent a person ID, approval, evidence, date, or completed control.
Use null and list the item under missing_information when evidence is absent. Choose only
IDs and validation tool names present in the supplied fictional context. Your output is
advisory: do not claim that a case was created, approved, closed, sent, or escalated.
Draft messages only; never address or contact a real person. State assumptions clearly.
For an employee lifecycle proposal, set lifecycle_event_type only when the request clearly
states onboarding or offboarding; otherwise leave it null and report it as missing. Set
subject_strategy to NEW_EMPLOYEE only when the request explicitly describes a new fictional
hire; copy an explicitly supplied fictional name, team and location but never invent them.
Do not calculate relative dates such as next week; PeopleOps Assurance Lab resolves them deterministically."""
        try:
            response = self._client.responses.parse(
                model=self.model,
                instructions=instructions,
                input=f"FICTIONAL CONTEXT\n{fictional_context}\n\nREQUEST\n{request_text}",
                text_format=CaseProposal,
                store=False,
                max_output_tokens=3_000,
            )
        except Exception as error:
            raise AIServiceError(
                "The AI service could not produce a proposal. Check the API key, model, "
                "network connection, and account access, then try again."
            ) from error
        if response.output_parsed is None:
            raise AIRefusalError(
                "The AI service declined this request. Rewrite it using fictional operational data."
            )
        return ProviderResult(
            proposal=response.output_parsed,
            response_id=getattr(response, "id", None),
        )


class OfflineDemoProposalProvider:
    """Zero-cost deterministic drafting for portfolio demonstrations and testing."""

    model = "offline/deterministic-draft-v1"

    def propose(self, *, request_text: str, fictional_context: str) -> ProviderResult:
        upper_request = request_text.upper()
        allowed_ids = set(
            re.findall(r"^- ((?:EMP|OPS|MGR)-\d+):", fictional_context, re.MULTILINE)
        )
        mentioned_ids = re.findall(r"(?:EMP|OPS|MGR)-\d+", upper_request)
        subject_id = next(
            (item for item in mentioned_ids if item.startswith("EMP-") and item in allowed_ids),
            None,
        )
        owner_id = next(
            (item for item in mentioned_ids if item.startswith("OPS-") and item in allowed_ids),
            None,
        )
        case_type = self._case_type(upper_request)
        lifecycle_event_type = self._lifecycle_event_type(upper_request)
        effective_date, _ = resolve_request_date(
            request_text, lifecycle_event_type=lifecycle_event_type
        )
        risk_level = self._risk_level(upper_request)
        subject_label = subject_id or "fictional employee"

        titles = {
            "EMPLOYEE_LIFECYCLE": f"Lifecycle control review — {subject_label}",
            "CAPACITY_COMPLIANCE": f"Capacity compliance review — {subject_label}",
            "COMPLIANCE_REVIEW": f"Approval and compliance review — {subject_label}",
            "DATA_QUALITY": f"Data-quality review — {subject_label}",
            "GENERAL_OPERATIONS": f"Operations control review — {subject_label}",
        }
        missing_information = []
        if not subject_id:
            missing_information.append("Select the fictional employee connected to the request.")
        if not owner_id:
            missing_information.append("Select a fictional operations owner during human review.")
        if not effective_date:
            missing_information.append("Confirm the effective date or control deadline.")
        if case_type == "EMPLOYEE_LIFECYCLE" and not lifecycle_event_type:
            missing_information.append("Confirm whether this is onboarding or offboarding.")

        tools = ["fictional_person_lookup", "required_field_check", "duplicate_case_check"]
        if effective_date:
            tools.append("deadline_check")
        if case_type in {"EMPLOYEE_LIFECYCLE", "COMPLIANCE_REVIEW"}:
            tools.append("approval_evidence_check")
        if case_type == "EMPLOYEE_LIFECYCLE":
            tools.append("lifecycle_control_check")
        if case_type == "CAPACITY_COMPLIANCE":
            tools.append("capacity_reconciliation_check")

        detected_risks = []
        if "APPROVAL" in upper_request or "EVIDENCE" in upper_request:
            detected_risks.append("Approval or evidence completeness requires human verification.")
        if any(word in upper_request for word in ("TERMINAT", "OFFBOARD", "ACCESS")):
            detected_risks.append("Access-removal and deadline evidence may require priority review.")
        if case_type == "CAPACITY_COMPLIANCE":
            detected_risks.append("Expected and reported fictional hours may require reconciliation.")
        if missing_information:
            detected_risks.append("Missing fields prevent the proposal from being accepted as written.")
        if not detected_risks:
            detected_risks.append("The request requires deterministic record checks before action.")

        steps = [
            "Review and complete every missing field in this proposal.",
            "Run the recommended deterministic checks against PeopleOps Assurance Lab records.",
            "Record a human decision and review note before creating a case.",
        ]
        summary = (
            f"Offline demonstration prepared a {case_type.lower().replace('_', ' ')} proposal "
            f"for {subject_label}. A person must verify the fields and evidence before acceptance."
        )
        return ProviderResult(
            proposal=CaseProposal(
                case_type=case_type,
                lifecycle_event_type=lifecycle_event_type,
                title=titles[case_type],
                subject_person_id=subject_id,
                owner_id=owner_id,
                risk_level=risk_level,
                effective_date=effective_date,
                missing_information=missing_information,
                recommended_validation_tools=tools,
                detected_risks=detected_risks,
                recommended_resolution_steps=steps,
                escalation_message_draft=(
                    "Draft only: please review the fictional request, confirm the missing "
                    "information, and attach the required control evidence."
                ),
                management_summary=summary,
                assumptions=[
                    "Offline demonstration uses deterministic keyword routing, not a language model.",
                    "Only identifiers explicitly present in the fictional request are preselected.",
                ],
            )
        )

    @staticmethod
    def _case_type(upper_request: str) -> str:
        if any(word in upper_request for word in ("TIMECARD", "CAPACITY", "HOURS", "BILLING")):
            return "CAPACITY_COMPLIANCE"
        if any(
            word in upper_request
            for word in ("ONBOARD", "OFFBOARD", "TERMINAT", "LEAVING", "LIFECYCLE", "ACCESS")
        ):
            return "EMPLOYEE_LIFECYCLE"
        if any(word in upper_request for word in ("DUPLICATE", "DATA QUALITY", "FILE", "COLUMN")):
            return "DATA_QUALITY"
        if any(word in upper_request for word in ("APPROVAL", "COMPLIANCE", "EVIDENCE")):
            return "COMPLIANCE_REVIEW"
        return "GENERAL_OPERATIONS"

    @staticmethod
    def _risk_level(upper_request: str) -> Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]:
        if "CRITICAL" in upper_request:
            return "CRITICAL"
        if "HIGH" in upper_request or any(
            word in upper_request
            for word in ("TERMINAT", "OFFBOARD", "LEAVING", "ACCESS REMAIN")
        ):
            return "HIGH"
        if "MEDIUM" in upper_request or any(
            word in upper_request for word in ("MISSING", "OVERDUE", "APPROVAL")
        ):
            return "MEDIUM"
        return "LOW"

    @staticmethod
    def _lifecycle_event_type(
        upper_request: str,
    ) -> Literal["ONBOARDING", "OFFBOARDING"] | None:
        if any(word in upper_request for word in ("OFFBOARD", "TERMINAT", "LEAVING")):
            return "OFFBOARDING"
        if any(word in upper_request for word in ("ONBOARD", "STARTING", "NEW HIRE")):
            return "ONBOARDING"
        return None


_LOCAL_PROPOSAL_INSTRUCTIONS = """You are the supervised case-drafting assistant inside
PeopleOps Assurance Lab, a fictional operations-control portfolio application. Return only valid JSON
matching the supplied schema. Never invent a person ID, owner, approval, evidence, date or
completed control. Use null and list the field under missing_information when it is absent.
Choose only identifiers and validation tools in the supplied fictional context. Everything is
advisory: do not claim that a case was created, approved, closed, sent or escalated. State
assumptions clearly and keep all people and records fictional. For an employee lifecycle
proposal, set lifecycle_event_type only when the request clearly states onboarding or
offboarding; otherwise leave it null and report it as missing. Set subject_strategy to
NEW_EMPLOYEE only for an explicit new fictional hire and copy only explicitly supplied
fictional name, team and location. Leave relative dates null; PeopleOps Assurance Lab resolves them with
deterministic lifecycle business-day rules."""


def _parse_local_proposal(text: str) -> CaseProposal:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.I)
    try:
        return CaseProposal.model_validate_json(cleaned)
    except (PydanticValidationError, ValueError):
        raise AIServiceError(
            "The hosted model returned an invalid structured proposal. No case was changed."
        ) from None


class GroqProposalProvider:
    """Free-tier hosted adapter returning the same strict proposal schema."""

    def __init__(
        self, *, api_key: str, model: str = DEFAULT_GROQ_MODEL, timeout: int = 120
    ) -> None:
        if not api_key.strip():
            raise AIServiceError("The Groq API key is not configured.")
        self.api_key = api_key
        self._model_name = model.strip() or DEFAULT_GROQ_MODEL
        self.model = f"groq/{self._model_name}"
        self.timeout = timeout

    def _chat(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        try:
            return groq_chat_completion(
                api_key=self.api_key,
                model=self._model_name,
                messages=messages,
                response_model=CaseProposal,
                timeout=self.timeout,
            )
        except GroqServiceError as error:
            raise AIServiceError(str(error)) from None

    def propose(self, *, request_text: str, fictional_context: str) -> ProviderResult:
        messages = [
            {
                "role": "system",
                "content": _LOCAL_PROPOSAL_INSTRUCTIONS,
            },
            {
                "role": "user",
                "content": (
                    f"FICTIONAL CONTEXT\n{fictional_context}\n\nREQUEST\n{request_text}"
                ),
            },
        ]
        response = self._chat(messages)
        content = str(response.get("content", ""))
        return ProviderResult(proposal=_parse_local_proposal(content))


def validate_synthetic_request(request_text: str, *, synthetic_confirmed: bool) -> str:
    """Reject empty, oversized, or apparently real-person input before an API call."""
    cleaned = request_text.strip()
    if not synthetic_confirmed:
        raise ValidationError("Confirm that the request contains synthetic data only.")
    if not cleaned:
        raise ValidationError("Operational request is required.")
    if len(cleaned) > MAX_REQUEST_CHARACTERS:
        raise ValidationError(
            f"Operational request must be {MAX_REQUEST_CHARACTERS:,} characters or fewer."
        )
    emails = re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", cleaned, re.I)
    if any(not email.lower().endswith("@example.test") for email in emails):
        raise ValidationError(
            "Only fictional example.test email addresses are allowed. Remove real-looking emails."
        )
    return cleaned


def build_fictional_context(connection: sqlite3.Connection) -> str:
    """Create a small allow-list context containing fictional identifiers only."""
    people = connection.execute(
        """SELECT person_id, full_name, role FROM people
           WHERE is_fictional = 1 ORDER BY person_id"""
    ).fetchall()
    person_lines = [f"- {row['person_id']}: {row['full_name']} ({row['role']})" for row in people]
    return "\n".join(
        [
            "Allowed fictional people:",
            *person_lines,
            "Allowed case types: " + ", ".join(CASE_TYPES),
            "Allowed validation tools: " + ", ".join(VALIDATION_TOOLS),
        ]
    )


def validate_proposal(
    connection: sqlite3.Connection,
    proposal: CaseProposal,
    *,
    allow_new_employee: bool = False,
) -> list[str]:
    """Apply deterministic checks to model output and return review blockers."""
    blockers = list(dict.fromkeys(item.strip() for item in proposal.missing_information if item.strip()))
    if proposal.case_type == "CAPACITY_COMPLIANCE":
        blockers.append(
            "Workforce compliance cases must be created by reconciling accepted capacity "
            "and timecard files, not from an AI draft."
        )
    if allow_new_employee and proposal.subject_strategy != "NEW_EMPLOYEE":
        blockers.append("Select New fictional employee as the case subject.")
    if not allow_new_employee and proposal.subject_strategy == "NEW_EMPLOYEE":
        blockers.append("Complete the new fictional employee review fields.")
    if allow_new_employee and proposal.case_type != "EMPLOYEE_LIFECYCLE":
        blockers.append("A new fictional employee can be created only for Employee Lifecycle.")
    if allow_new_employee and proposal.lifecycle_event_type != "ONBOARDING":
        blockers.append("A new fictional employee must begin with an Onboarding workflow.")
    if not proposal.subject_person_id and not allow_new_employee:
        blockers.append("A fictional subject person must be selected.")
    elif proposal.subject_person_id and connection.execute(
        "SELECT 1 FROM people WHERE person_id = ? AND is_fictional = 1",
        (proposal.subject_person_id,),
    ).fetchone() is None:
        blockers.append("The proposed subject person ID is not in PeopleOps Assurance Lab.")
    if not proposal.owner_id:
        blockers.append("A fictional operations owner must be selected.")
    elif connection.execute(
        """SELECT 1 FROM people WHERE person_id = ? AND is_fictional = 1
           AND role = 'OPERATIONS'""",
        (proposal.owner_id,),
    ).fetchone() is None:
        blockers.append("The proposed owner is not a fictional operations owner.")
    if proposal.effective_date is None:
        blockers.append("An effective date must be selected.")
    if proposal.case_type == "EMPLOYEE_LIFECYCLE" and not proposal.lifecycle_event_type:
        blockers.append("Select Onboarding or Offboarding for the lifecycle workflow.")
    if proposal.case_type != "EMPLOYEE_LIFECYCLE" and proposal.lifecycle_event_type:
        blockers.append("Lifecycle event type applies only to Employee Lifecycle cases.")
    if not proposal.recommended_validation_tools:
        blockers.append("At least one deterministic validation tool should be selected.")
    return list(dict.fromkeys(blockers))


def _next_identifier(
    connection: sqlite3.Connection, *, table: str, column: str, prefix: str
) -> str:
    allowed = {("ai_requests", "request_id", "AIR"), ("ai_reviews", "review_id", "AIV")}
    if (table, column, prefix) not in allowed:
        raise RuntimeError("Unsupported AI identifier sequence")
    rows = connection.execute(
        f"SELECT {column} FROM {table} WHERE {column} LIKE ?", (f"{prefix}-%",)
    ).fetchall()
    numbers = [
        int(row[0].removeprefix(f"{prefix}-"))
        for row in rows
        if row[0].removeprefix(f"{prefix}-").isdigit()
    ]
    return f"{prefix}-{max(numbers, default=0) + 1:04d}"


def generate_proposal(
    connection: sqlite3.Connection,
    *,
    request_text: str,
    requested_by: str,
    synthetic_confirmed: bool,
    provider: ProposalProvider,
) -> tuple[str, CaseProposal]:
    """Call the provider, persist its proposal, and audit without creating a case."""
    cleaned = validate_synthetic_request(
        request_text, synthetic_confirmed=synthetic_confirmed
    )
    if connection.execute(
        "SELECT 1 FROM people WHERE person_id = ? AND is_fictional = 1", (requested_by,)
    ).fetchone() is None:
        raise ValidationError("Requesting person was not found.")
    existing_route = route_existing_case_request(connection, cleaned)
    if existing_route is not None:
        raise ExistingCaseRequestError(existing_route)
    if has_existing_case_intent(cleaned):
        if re.search(
            r"\b(capacity|timecard|reported hours|discrepancy|reconciliation)\b",
            cleaned.casefold(),
        ):
            raise ValidationError(
                "No linked workforce compliance case matched this fictional person or ID. "
                "Open Workforce compliance and review an existing reconciliation, or upload "
                "accepted synthetic files and run a new reconciliation."
            )
        raise ValidationError(
            "This appears to concern an existing case, but PeopleOps Assurance Lab could not match one. "
            "Include the fictional CASE ID or the person's complete fictional name, then try again."
        )
    if re.search(
        r"\b(create|new|open|draft|start|reconcile)\b[^.]*\b(capacity|timecard|discrepancy|reconciliation)\b",
        cleaned.casefold(),
    ):
        raise ValidationError(
            "Workforce compliance findings must begin with accepted synthetic files. Open "
            "Workforce compliance, upload the expected-capacity and reported-timecard files, "
            "then run reconciliation."
        )
    request_id = _next_identifier(
        connection, table="ai_requests", column="request_id", prefix="AIR"
    )
    created_at = utc_now()
    try:
        result = provider.propose(
            request_text=cleaned,
            fictional_context=build_fictional_context(connection),
        )
    except AIRefusalError:
        _record_request_result(
            connection,
            request_id=request_id,
            request_text=cleaned,
            requested_by=requested_by,
            model=provider.model,
            status="REFUSED",
            action="AI_REQUEST_REFUSED",
            created_at=created_at,
        )
        raise
    except AIServiceError:
        _record_request_result(
            connection,
            request_id=request_id,
            request_text=cleaned,
            requested_by=requested_by,
            model=provider.model,
            status="ERROR",
            action="AI_REQUEST_FAILED",
            created_at=created_at,
        )
        raise

    normalized_proposal = normalize_proposal_for_request(
        result.proposal,
        cleaned,
        reference_date=date.today(),
    )
    normalized_proposal = reconcile_existing_subject(
        connection, normalized_proposal, cleaned
    )
    _record_request_result(
        connection,
        request_id=request_id,
        request_text=cleaned,
        requested_by=requested_by,
        model=provider.model,
        status="COMPLETED",
        action="AI_PROPOSAL_GENERATED",
        created_at=created_at,
        response_id=result.response_id,
        proposal_json=normalized_proposal.model_dump_json(),
    )
    return request_id, normalized_proposal


def _record_request_result(
    connection: sqlite3.Connection,
    *,
    request_id: str,
    request_text: str,
    requested_by: str,
    model: str,
    status: str,
    action: str,
    created_at: str,
    response_id: str | None = None,
    proposal_json: str | None = None,
) -> None:
    with connection:
        connection.execute(
            """INSERT INTO ai_requests
               (request_id, request_text, requested_by, model, status, response_id,
                proposal_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                request_id,
                request_text,
                requested_by,
                model,
                status,
                response_id,
                proposal_json,
                created_at,
            ),
        )
        record_audit_event(
            connection,
            case_id=None,
            entity_type="AI_REQUEST",
            entity_id=request_id,
            action=action,
            actor_id=requested_by,
            details={"model": model, "status": status},
        )


def review_proposal(
    connection: sqlite3.Connection,
    *,
    request_id: str,
    reviewer_id: str,
    decision: Literal["ACCEPTED", "EDITED", "REJECTED"],
    review_note: str,
    proposal: CaseProposal | None = None,
    new_employee_details: dict[str, str] | None = None,
) -> str | None:
    """Record a human decision; accepted proposals create an ordinary open case."""
    request_row = connection.execute(
        "SELECT * FROM ai_requests WHERE request_id = ?", (request_id,)
    ).fetchone()
    if request_row is None or request_row["status"] != "COMPLETED":
        raise ValidationError("A completed AI proposal was not found.")
    if connection.execute(
        "SELECT 1 FROM ai_reviews WHERE request_id = ?", (request_id,)
    ).fetchone():
        raise ValidationError("This AI proposal has already been reviewed.")
    if connection.execute(
        "SELECT 1 FROM people WHERE person_id = ? AND is_fictional = 1", (reviewer_id,)
    ).fetchone() is None:
        raise ValidationError("Reviewer was not found.")
    note = review_note.strip()
    if not note:
        raise ValidationError("Human review note is required.")
    if decision not in {"ACCEPTED", "EDITED", "REJECTED"}:
        raise ValidationError("Review decision is invalid.")

    review_id = _next_identifier(
        connection, table="ai_reviews", column="review_id", prefix="AIV"
    )
    applied_case_id = None
    with connection:
        if decision != "REJECTED":
            if proposal is None:
                raise ValidationError("A reviewed case proposal is required.")
            if new_employee_details is not None:
                employee_name = new_employee_details.get("full_name", "").strip()
                employee_team = new_employee_details.get("team", "").strip()
                employee_location = new_employee_details.get("location", "").strip()
                proposal = proposal.model_copy(
                    update={
                        "subject_strategy": "NEW_EMPLOYEE",
                        "new_employee_name": employee_name or None,
                        "new_employee_team": employee_team or None,
                        "new_employee_location": employee_location or None,
                        "missing_information": resolve_review_missing_information(
                            proposal.missing_information,
                            subject_strategy="NEW_EMPLOYEE",
                            subject_person_id=None,
                            new_employee_name=employee_name or None,
                            new_manager_id=new_employee_details.get("manager_id") or None,
                            new_employee_team=employee_team or None,
                            new_employee_location=employee_location or None,
                            owner_id=proposal.owner_id,
                            effective_date=proposal.effective_date,
                            lifecycle_event_type=proposal.lifecycle_event_type,
                            case_type=proposal.case_type,
                        ),
                    }
                )
            blockers = validate_proposal(
                connection, proposal, allow_new_employee=new_employee_details is not None
            )
            if blockers:
                raise ValidationError("Resolve these review items: " + "; ".join(blockers))
            if new_employee_details is not None:
                _, applied_case_id = create_fictional_employee_onboarding(
                    connection,
                    full_name=new_employee_details.get("full_name", ""),
                    team=new_employee_details.get("team", ""),
                    location=new_employee_details.get("location", ""),
                    manager_id=new_employee_details.get("manager_id", ""),
                    owner_id=proposal.owner_id or "",
                    effective_date=proposal.effective_date or "",
                    risk_level=proposal.risk_level,
                    actor_id=reviewer_id,
                    title=proposal.title,
                    manage_transaction=False,
                )
            elif proposal.case_type == "EMPLOYEE_LIFECYCLE":
                applied_case_id = create_lifecycle_case(
                    connection,
                    event_type=proposal.lifecycle_event_type or "",
                    subject_person_id=proposal.subject_person_id or "",
                    risk_level=proposal.risk_level,
                    owner_id=proposal.owner_id or "",
                    effective_date=proposal.effective_date or "",
                    actor_id=reviewer_id,
                    title=proposal.title,
                    manage_transaction=False,
                )
            else:
                applied_case_id = create_case(
                    connection,
                    case_type=proposal.case_type,
                    title=proposal.title,
                    subject_person_id=proposal.subject_person_id or "",
                    risk_level=proposal.risk_level,
                    owner_id=proposal.owner_id or "",
                    effective_date=proposal.effective_date or "",
                    actor_id=reviewer_id,
                    manage_transaction=False,
                )
        connection.execute(
            """INSERT INTO ai_reviews
               (review_id, request_id, reviewer_id, decision, review_note,
                applied_case_id, reviewed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                review_id,
                request_id,
                reviewer_id,
                decision,
                note,
                applied_case_id,
                utc_now(),
            ),
        )
        record_audit_event(
            connection,
            case_id=applied_case_id,
            entity_type="AI_REVIEW",
            entity_id=review_id,
            action="AI_PROPOSAL_REVIEWED",
            actor_id=reviewer_id,
            details={
                "decision": decision,
                "request_id": request_id,
                "applied_case_id": applied_case_id,
            },
        )
    return applied_case_id


def list_ai_activity(connection: sqlite3.Connection) -> list[dict[str, object]]:
    """List recent request and human-review outcomes without exposing credentials."""
    rows = connection.execute(
        """SELECT r.request_id, r.created_at, r.model, r.status, r.requested_by,
                  v.decision, v.reviewer_id, v.applied_case_id, v.reviewed_at,
                  c.case_type, e.event_type AS lifecycle_event_type,
                  cr.discrepancy_type
           FROM ai_requests AS r
           LEFT JOIN ai_reviews AS v ON v.request_id = r.request_id
           LEFT JOIN cases AS c ON c.case_id = v.applied_case_id
           LEFT JOIN lifecycle_events AS e ON e.case_id = v.applied_case_id
           LEFT JOIN capacity_reconciliations AS cr ON cr.case_id = v.applied_case_id
           ORDER BY r.created_at DESC, r.request_id DESC LIMIT 100"""
    ).fetchall()
    activity = [dict(row) for row in rows]
    for item in activity:
        item["created_workflow"] = (
            case_workflow_label(
                item.pop("case_type"),
                lifecycle_event_type=item.pop("lifecycle_event_type"),
                discrepancy_type=item.pop("discrepancy_type"),
            )
            if item["applied_case_id"]
            else "No case created"
        )
    return activity


def load_proposal(connection: sqlite3.Connection, request_id: str) -> CaseProposal:
    """Load one saved structured proposal for continued human review."""
    row = connection.execute(
        """SELECT proposal_json, request_text, created_at FROM ai_requests
           WHERE request_id = ? AND status = 'COMPLETED'""",
        (request_id,),
    ).fetchone()
    if row is None or not row["proposal_json"]:
        raise ValidationError("Completed AI proposal was not found.")
    existing_route = route_existing_case_request(connection, str(row["request_text"]))
    if existing_route is not None:
        raise ExistingCaseRequestError(existing_route)
    proposal = CaseProposal.model_validate(json.loads(row["proposal_json"]))
    try:
        reference_date = date.fromisoformat(str(row["created_at"])[:10])
    except ValueError:
        reference_date = date.today()
    normalized = normalize_proposal_for_request(
        proposal,
        str(row["request_text"]),
        reference_date=reference_date,
    )
    return reconcile_existing_subject(connection, normalized, str(row["request_text"]))
