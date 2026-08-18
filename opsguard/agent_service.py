"""Bounded, human-supervised operations investigation agent.

The model may choose and call only the read-only tools in this module. Any proposed
write is represented as structured data and is applied only by ``review_agent_run``
after an explicit human decision.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError as PydanticValidationError, model_validator

from opsguard.ai_service import (
    AIServiceError,
    resolve_fictional_person_reference,
    validate_synthetic_request,
)
from opsguard.audit_service import record_audit_event, utc_now
from opsguard.capacity_service import add_case_note
from opsguard.case_service import (
    ValidationError,
    add_exception,
    add_task,
    change_case_status,
    create_case,
    get_case_closure_readiness,
)
from opsguard.lifecycle_service import list_lifecycle_items
from opsguard.groq_service import DEFAULT_GROQ_MODEL, GroqServiceError, groq_chat_completion
from opsguard.workflow_labels import case_workflow_label


MAX_AGENT_TOOL_CALLS = 10
DEFAULT_OPENAI_AGENT_MODEL = "gpt-5.6-luna"

ACTION_TYPES = (
    "CREATE_CASE",
    "ADD_TASK",
    "ADD_EXCEPTION",
    "ADD_NOTE",
    "CLOSE_CASE",
    "NO_ACTION",
)
TOOL_NAMES = (
    "lookup_fictional_person",
    "find_related_cases",
    "inspect_case_record",
    "check_deadlines",
    "check_approval_evidence",
    "check_capacity_records",
    "read_case_audit_history",
    "check_case_closure_readiness",
    "summarize_control_queue",
)


class AgentServiceError(RuntimeError):
    """Safe agent error that does not expose credentials or raw provider responses."""


class AgentLimitError(AgentServiceError):
    """Raised when an agent exceeds its bounded investigation allowance."""


class RecommendedAction(BaseModel):
    """One limited write that a human may review and apply."""

    model_config = ConfigDict(extra="forbid")

    action_type: Literal[
        "CREATE_CASE",
        "ADD_TASK",
        "ADD_EXCEPTION",
        "ADD_NOTE",
        "CLOSE_CASE",
        "NO_ACTION",
    ]
    reason: str = Field(min_length=3, max_length=1_000)
    case_id: str | None = None
    case_type: str | None = None
    title: str | None = Field(default=None, max_length=160)
    subject_person_id: str | None = None
    owner_id: str | None = None
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None
    due_date: date | None = None
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2_000)
    note: str | None = Field(default=None, max_length=2_000)

    @model_validator(mode="after")
    def required_action_fields(self) -> "RecommendedAction":
        required: dict[str, tuple[str, ...]] = {
            "CREATE_CASE": (
                "case_type", "title", "subject_person_id", "owner_id", "risk_level", "due_date"
            ),
            "ADD_TASK": ("case_id", "title", "owner_id", "due_date"),
            "ADD_EXCEPTION": (
                "case_id", "category", "description", "owner_id", "risk_level", "due_date"
            ),
            "ADD_NOTE": ("case_id", "note"),
            "CLOSE_CASE": ("case_id",),
        }
        missing = [name for name in required.get(self.action_type, ()) if not getattr(self, name)]
        if missing:
            raise ValueError(f"{self.action_type} is missing: {', '.join(missing)}")
        return self


class AgentConclusion(BaseModel):
    """Structured, evidence-linked result produced after the tool loop."""

    model_config = ConfigDict(extra="forbid")

    executive_summary: str = Field(min_length=3, max_length=2_000)
    findings: list[str] = Field(max_length=15)
    evidence_used: list[str] = Field(max_length=20)
    missing_evidence: list[str] = Field(max_length=15)
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    recommended_action: RecommendedAction
    confidence_note: str = Field(min_length=3, max_length=1_000)


@dataclass(frozen=True)
class AgentProviderResult:
    conclusion: AgentConclusion
    response_id: str | None = None


class AgentProvider(Protocol):
    provider_name: str
    model: str

    def investigate(
        self,
        *,
        request_text: str,
        tool_schemas: list[dict[str, Any]],
        execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
    ) -> AgentProviderResult:
        """Run a bounded tool-using investigation and return a structured conclusion."""


def _iso_date(value: str | None) -> date:
    if not value:
        return date.today()
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise AgentServiceError("The tool date must use YYYY-MM-DD format.") from None


def _rows(connection: sqlite3.Connection, query: str, parameters: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def _case_rows_with_labels(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for row in rows:
        row["workflow_label"] = case_workflow_label(
            row.get("case_type"),
            lifecycle_event_type=row.get("lifecycle_event_type"),
            discrepancy_type=row.get("discrepancy_type"),
        )
    return rows


def _require_fictional_person(connection: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    row = connection.execute(
        """SELECT person_id, employee_code, full_name, role, manager_id, team, location
           FROM people WHERE person_id = ? AND is_fictional = 1""",
        (person_id,),
    ).fetchone()
    if row is None:
        raise AgentServiceError("The fictional person ID was not found.")
    return dict(row)


def execute_read_only_tool(
    connection: sqlite3.Connection, tool_name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    """Execute one allow-listed, parameterized, read-only investigation tool."""
    if tool_name == "lookup_fictional_person":
        return {"person": _require_fictional_person(connection, str(arguments.get("person_id", "")))}

    if tool_name == "find_related_cases":
        person_id = str(arguments.get("person_id", ""))
        _require_fictional_person(connection, person_id)
        return {
            "cases": _case_rows_with_labels(_rows(
                connection,
                """SELECT c.case_id, c.case_type, c.title, c.status, c.risk_level,
                          c.owner_id, c.effective_date,
                          e.event_type AS lifecycle_event_type, r.discrepancy_type
                   FROM cases AS c
                   LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
                   LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
                   WHERE c.subject_person_id = ?
                   ORDER BY CASE c.status WHEN 'CLOSED' THEN 1 ELSE 0 END,
                            c.case_id DESC LIMIT 20""",
                (person_id,),
            ))
        }

    case_id = str(arguments.get("case_id", ""))
    if tool_name in {
        "inspect_case_record", "check_deadlines", "check_approval_evidence",
        "read_case_audit_history", "check_case_closure_readiness",
    }:
        case = connection.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        if case is None:
            raise AgentServiceError("The case ID was not found.")

    if tool_name == "inspect_case_record":
        case = dict(connection.execute(
            """SELECT c.*, subject.full_name AS subject_name, owner.full_name AS owner_name,
                      e.event_type AS lifecycle_event_type, r.discrepancy_type
               FROM cases c JOIN people subject ON subject.person_id = c.subject_person_id
               JOIN people owner ON owner.person_id = c.owner_id
               LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
               LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
               WHERE c.case_id = ?""",
            (case_id,),
        ).fetchone())
        case["workflow_label"] = case_workflow_label(
            case["case_type"],
            lifecycle_event_type=case["lifecycle_event_type"],
            discrepancy_type=case["discrepancy_type"],
        )
        return {
            "case": case,
            "tasks": _rows(connection, "SELECT task_id, title, owner_id, due_date, status FROM tasks WHERE case_id = ? ORDER BY task_id", (case_id,)),
            "approvals": _rows(connection, "SELECT approval_id, summary, approver_id, decision, comments FROM approvals WHERE case_id = ? ORDER BY approval_id", (case_id,)),
            "exceptions": _rows(connection, "SELECT exception_id, category, description, severity, status, owner_id, due_date FROM exceptions WHERE case_id = ? ORDER BY exception_id", (case_id,)),
            "lifecycle_items": _rows(connection, "SELECT item_id, item_type, item_name, requires_approval, approval_status, status, due_date FROM lifecycle_items WHERE case_id = ? ORDER BY item_id", (case_id,)),
            "capacity_records": _rows(connection, "SELECT reconciliation_id, reporting_period, expected_hours, reported_hours, variance_hours, discrepancy_type, severity FROM capacity_reconciliations WHERE case_id = ?", (case_id,)),
            "capacity_corrections": _rows(
                connection,
                """SELECT x.correction_id, x.reconciliation_id, x.resolution_type,
                          x.corrected_hours, x.recovered_hours, x.evidence,
                          x.actor_id, x.created_at
                   FROM capacity_corrections AS x
                   JOIN capacity_reconciliations AS r
                     ON r.reconciliation_id = x.reconciliation_id
                   WHERE r.case_id = ? ORDER BY x.created_at DESC""",
                (case_id,),
            ),
        }

    if tool_name == "check_case_closure_readiness":
        return {
            "readiness": get_case_closure_readiness(
                connection, case_id=case_id
            )
        }

    if tool_name == "check_deadlines":
        as_of = _iso_date(arguments.get("as_of"))
        deadlines: list[dict[str, Any]] = []
        for table, id_column, title_column, open_clause in (
            ("tasks", "task_id", "title", "status != 'COMPLETE'"),
            ("exceptions", "exception_id", "description", "status = 'OPEN'"),
        ):
            for row in _rows(connection, f"SELECT {id_column} AS item_id, {title_column} AS item, due_date FROM {table} WHERE case_id = ? AND {open_clause}", (case_id,)):
                due = date.fromisoformat(row["due_date"])
                row["deadline_state"] = "OVERDUE" if due < as_of else ("DUE_TODAY" if due == as_of else "ON_TRACK")
                row["days_overdue"] = max((as_of - due).days, 0)
                deadlines.append(row)
        lifecycle = list_lifecycle_items(connection, case_id=case_id, as_of=as_of)
        deadlines.extend({"item_id": item["item_id"], "item": item["item_name"], "due_date": item["due_date"], "deadline_state": item["sla_state"], "days_overdue": item["days_overdue"]} for item in lifecycle if item["status"] not in {"COMPLETE", "NOT_REQUIRED"})
        return {"as_of": as_of.isoformat(), "deadlines": deadlines}

    if tool_name == "check_approval_evidence":
        return {
            "case_approvals": _rows(connection, "SELECT approval_id, summary, approver_id, decision, decided_at FROM approvals WHERE case_id = ?", (case_id,)),
            "lifecycle_approvals": _rows(connection, "SELECT item_id, item_name, approval_status, status FROM lifecycle_items WHERE case_id = ? AND requires_approval = 1", (case_id,)),
        }

    if tool_name == "check_capacity_records":
        person_id = str(arguments.get("person_id", ""))
        _require_fictional_person(connection, person_id)
        capacity_records = _rows(connection, """SELECT reconciliation_id, run_id, reporting_period, expected_hours,
                   reported_hours, variance_hours, discrepancy_type, severity,
                   fictional_billing_at_risk, fictional_overbilling_exposure, case_id
                   FROM capacity_reconciliations WHERE employee_id = ?
                   ORDER BY reporting_period DESC LIMIT 20""", (person_id,))
        for row in capacity_records:
            row["workflow_label"] = case_workflow_label(
                "CAPACITY_COMPLIANCE", discrepancy_type=row["discrepancy_type"]
            )
            row["corrections"] = _rows(
                connection,
                """SELECT correction_id, resolution_type, corrected_hours,
                          recovered_hours, evidence, actor_id, created_at
                   FROM capacity_corrections WHERE reconciliation_id = ?
                   ORDER BY created_at DESC""",
                (row["reconciliation_id"],),
            )
        return {"capacity_records": capacity_records}

    if tool_name == "read_case_audit_history":
        return {"audit_events": _rows(connection, """SELECT audit_id, entity_type, entity_id, action, actor_id, details, occurred_at
                   FROM audit_events WHERE case_id = ? ORDER BY audit_id DESC LIMIT 30""", (case_id,))}

    if tool_name == "summarize_control_queue":
        as_of = _iso_date(arguments.get("as_of"))
        return {
            "as_of": as_of.isoformat(),
            "counts": {
                "open_cases": connection.execute("SELECT COUNT(*) FROM cases WHERE status != 'CLOSED'").fetchone()[0],
                "high_risk_open_cases": connection.execute("SELECT COUNT(*) FROM cases WHERE status != 'CLOSED' AND risk_level IN ('HIGH', 'CRITICAL')").fetchone()[0],
                "pending_approvals": connection.execute("SELECT COUNT(*) FROM approvals WHERE decision = 'PENDING'").fetchone()[0] + connection.execute("SELECT COUNT(*) FROM lifecycle_items WHERE requires_approval = 1 AND approval_status = 'PENDING'").fetchone()[0],
                "overdue_tasks": connection.execute("SELECT COUNT(*) FROM tasks WHERE status != 'COMPLETE' AND due_date < ?", (as_of.isoformat(),)).fetchone()[0],
                "open_exceptions": connection.execute("SELECT COUNT(*) FROM exceptions WHERE status = 'OPEN'").fetchone()[0],
            },
            "priority_cases": _case_rows_with_labels(_rows(connection, """SELECT c.case_id, c.case_type,
                          c.title, c.status, c.risk_level, c.owner_id, c.effective_date,
                          e.event_type AS lifecycle_event_type, r.discrepancy_type
                   FROM cases AS c
                   LEFT JOIN lifecycle_events AS e ON e.case_id = c.case_id
                   LEFT JOIN capacity_reconciliations AS r ON r.case_id = c.case_id
                   WHERE c.status != 'CLOSED' ORDER BY CASE c.risk_level
                   WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END,
                   c.effective_date LIMIT 10""")),
        }

    raise AgentServiceError("The requested investigation tool is not allowed.")


def agent_tool_schemas() -> list[dict[str, Any]]:
    """Return portable JSON tool definitions used by Groq and OpenAI."""
    descriptions = {
        "lookup_fictional_person": ("Look up an allowed fictional person.", {"person_id": {"type": "string"}}, ["person_id"]),
        "find_related_cases": ("Find cases for a fictional person.", {"person_id": {"type": "string"}}, ["person_id"]),
        "inspect_case_record": ("Inspect a case and its attached tasks, approvals, exceptions, lifecycle items and capacity record.", {"case_id": {"type": "string"}}, ["case_id"]),
        "check_deadlines": ("Calculate written deadline states for a case.", {"case_id": {"type": "string"}, "as_of": {"type": ["string", "null"], "description": "YYYY-MM-DD date, or null to use today"}}, ["case_id", "as_of"]),
        "check_approval_evidence": ("Read generic and lifecycle approval evidence for a case.", {"case_id": {"type": "string"}}, ["case_id"]),
        "check_capacity_records": ("Read capacity reconciliation results for a fictional person.", {"person_id": {"type": "string"}}, ["person_id"]),
        "read_case_audit_history": ("Read the latest immutable audit events for a case.", {"case_id": {"type": "string"}}, ["case_id"]),
        "check_case_closure_readiness": ("Apply PeopleOps Assurance Lab's deterministic closure rule and return every blocker. This tool must be used before recommending case closure.", {"case_id": {"type": "string"}}, ["case_id"]),
        "summarize_control_queue": ("Summarize the current control queue when no case or person ID is known.", {"as_of": {"type": ["string", "null"], "description": "YYYY-MM-DD date, or null to use today"}}, ["as_of"]),
    }
    return [{"type": "function", "function": {"name": name, "description": description, "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}} for name, (description, properties, required) in descriptions.items()]


class OfflineDemoAgentProvider:
    """Zero-cost deterministic demonstration of the same bounded agent workflow."""

    provider_name = "OFFLINE_DEMO"
    model = "deterministic-demo-v1"

    def investigate(self, *, request_text: str, tool_schemas: list[dict[str, Any]], execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]]) -> AgentProviderResult:
        del tool_schemas
        case_ids = list(dict.fromkeys(re.findall(r"CASE-\d{4,}", request_text.upper())))
        person_ids = list(dict.fromkeys(re.findall(r"(?:EMP|OPS|MGR)-\d{3,}", request_text.upper())))
        evidence: list[str] = []
        findings: list[str] = []
        missing: list[str] = []
        action = RecommendedAction(action_type="NO_ACTION", reason="No safe write is needed from the available evidence.")
        risk: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "LOW"

        if person_ids:
            person_id = person_ids[0]
            person = execute_tool("lookup_fictional_person", {"person_id": person_id})["person"]
            evidence.append(f"Person record {person_id} ({person['full_name']})")
            related = execute_tool("find_related_cases", {"person_id": person_id})["cases"]
            evidence.append(f"Related-case search returned {len(related)} case(s)")
            if not case_ids and related:
                lowered_request = request_text.casefold()
                preferred_type = (
                    "CAPACITY_COMPLIANCE"
                    if re.search(r"\b(capacity|timecard|reported hours|discrepancy|reconciliation)\b", lowered_request)
                    else "EMPLOYEE_LIFECYCLE"
                    if re.search(r"\b(onboard|offboard|lifecycle)\b", lowered_request)
                    else None
                )
                preferred = next(
                    (item for item in related if item["case_type"] == preferred_type),
                    related[0],
                )
                case_ids.append(preferred["case_id"])
            execute_tool("check_capacity_records", {"person_id": person_id})
        elif not case_ids:
            queue = execute_tool("summarize_control_queue", {})
            counts = queue["counts"]
            findings.append(f"The queue contains {counts['open_cases']} open cases and {counts['open_exceptions']} open exceptions.")
            evidence.append("Current deterministic control-queue summary")
            if queue["priority_cases"]:
                case_ids.append(queue["priority_cases"][0]["case_id"])

        if case_ids:
            case_id = case_ids[0]
            record = execute_tool("inspect_case_record", {"case_id": case_id})
            deadlines = execute_tool("check_deadlines", {"case_id": case_id})["deadlines"]
            approvals = execute_tool("check_approval_evidence", {"case_id": case_id})
            execute_tool("read_case_audit_history", {"case_id": case_id})
            case = record["case"]
            evidence.extend([f"Case record {case_id}", f"Deadline check for {case_id}", f"Approval evidence for {case_id}", f"Immutable audit history for {case_id}"])
            overdue = [item for item in deadlines if item["deadline_state"] == "OVERDUE"]
            pending = [item for item in approvals["case_approvals"] if item["decision"] == "PENDING"] + [item for item in approvals["lifecycle_approvals"] if item["approval_status"] == "PENDING"]
            closure_requested = bool(
                re.search(
                    r"\b(close|closed|closing|closure|ready to close|can be closed)\b",
                    request_text.casefold(),
                )
            )
            findings.append(f"{case_id} is {case['status']} with {case['risk_level']} recorded risk.")
            findings.append(f"Found {len(overdue)} overdue item(s) and {len(pending)} pending approval(s).")
            risk = "CRITICAL" if case["risk_level"] == "CRITICAL" or any(int(item["days_overdue"]) >= 6 for item in overdue) else ("HIGH" if overdue or pending or case["risk_level"] == "HIGH" else case["risk_level"])
            if closure_requested:
                readiness = execute_tool(
                    "check_case_closure_readiness", {"case_id": case_id}
                )["readiness"]
                evidence.append(f"Deterministic closure-readiness check for {case_id}")
                if readiness["eligible"]:
                    findings.append(
                        "Every deterministic closure requirement passed at investigation time."
                    )
                    action = RecommendedAction(
                        action_type="CLOSE_CASE",
                        case_id=case_id,
                        reason=(
                            "All stored tasks, approvals, required lifecycle controls and "
                            "critical-exception checks passed. A human may approve closure."
                        ),
                    )
                else:
                    findings.extend(
                        f"Closure blocker: {item['message']}"
                        for item in readiness["blockers"]
                    )
                    action = RecommendedAction(
                        action_type="NO_ACTION",
                        reason=(
                            "Closure cannot be recommended while deterministic blockers remain."
                        ),
                    )
            elif overdue:
                first = overdue[0]
                action = RecommendedAction(action_type="ADD_NOTE", case_id=case_id, note=f"Agent investigation identified {len(overdue)} overdue control item(s) as of {date.today().isoformat()}; human follow-up is required.", reason="Preserve the investigation finding without changing a control decision.")
            elif pending:
                action = RecommendedAction(action_type="ADD_NOTE", case_id=case_id, note=f"Agent investigation identified {len(pending)} pending approval item(s); approval evidence requires human follow-up.", reason="Record the evidence gap while leaving the approval decision to the assigned person.")
            else:
                findings.append("No overdue deadline or pending approval was found in the inspected case.")
        else:
            missing.append("Include a fictional person ID or case ID for a case-specific investigation.")

        return AgentProviderResult(conclusion=AgentConclusion(
            executive_summary="A bounded read-only investigation was completed against PeopleOps Assurance Lab records. Review the evidence and proposed action before applying anything.",
            findings=findings or ["No case-specific control issue was established."],
            evidence_used=evidence,
            missing_evidence=missing,
            risk_level=risk,
            recommended_action=action,
            confidence_note="Offline demonstration mode uses deterministic routing rather than a language model; its evidence is real PeopleOps Assurance Lab data, but its narrative is deliberately simple.",
        ))


_AGENT_INSTRUCTIONS = """You are the bounded Operations Investigation Agent in PeopleOps Assurance Lab, a fictional portfolio application. Use the supplied read-only tools to investigate the request. Never invent IDs, evidence, approvals, dates, or tool results. Do not claim that you already approved, rejected, closed, resolved, sent, or modified anything. You may recommend CLOSE_CASE only after calling check_case_closure_readiness for that exact case and observing eligible=true. The recommendation remains a proposal until a human explicitly applies it, and PeopleOps Assurance Lab rechecks eligibility at that moment. Use no more tools than necessary. Recommend at most one limited action. Prefer NO_ACTION when evidence is insufficient. Approval decisions always remain human."""

_GROQ_TOOL_INSTRUCTIONS = _AGENT_INSTRUCTIONS + """ While read-only tools are available, gather only the evidence needed for the request. Never attempt to call a tool named json. When no more evidence is needed, respond with exactly EVIDENCE_COMPLETE; the application will request the structured conclusion separately."""

_CONCLUSION_INSTRUCTIONS = "Your final response must be only valid JSON matching the supplied conclusion schema."


def _conclusion_schema_text() -> str:
    return json.dumps(AgentConclusion.model_json_schema(), separators=(",", ":"))


def _parse_conclusion(text: str) -> AgentConclusion:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.I)
    try:
        return AgentConclusion.model_validate_json(cleaned)
    except (PydanticValidationError, ValueError):
        raise AgentServiceError("The agent returned an invalid structured conclusion. No action was applied.") from None


class GroqAgentProvider:
    """Free-tier Groq adapter implementing a multi-turn tool-calling loop."""

    provider_name = "GROQ"

    def __init__(
        self, *, api_key: str, model: str = DEFAULT_GROQ_MODEL, timeout: int = 120
    ) -> None:
        if not api_key.strip():
            raise AgentServiceError("The Groq API key is not configured.")
        self.api_key = api_key
        self._model_name = model.strip() or DEFAULT_GROQ_MODEL
        self.model = f"groq/{self._model_name}"
        self.timeout = timeout

    def _chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        structured: bool = False,
    ) -> dict[str, Any]:
        try:
            return groq_chat_completion(
                api_key=self.api_key,
                model=self._model_name,
                messages=messages,
                tools=tools,
                response_model=AgentConclusion if structured else None,
                timeout=self.timeout,
            )
        except GroqServiceError as error:
            raise AgentServiceError(str(error)) from None

    def investigate(self, *, request_text: str, tool_schemas: list[dict[str, Any]], execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]]) -> AgentProviderResult:
        messages: list[dict[str, Any]] = [{"role": "system", "content": _GROQ_TOOL_INSTRUCTIONS}, {"role": "user", "content": request_text}]
        for _ in range(MAX_AGENT_TOOL_CALLS + 1):
            message = self._chat(messages, tool_schemas)
            messages.append(message)
            calls = message.get("tool_calls") or []
            if not calls:
                messages.append(
                    {
                        "role": "user",
                        "content": _CONCLUSION_INSTRUCTIONS + " Return the final investigation conclusion now.",
                    }
                )
                final_message = self._chat(messages, structured=True)
                return AgentProviderResult(
                    conclusion=_parse_conclusion(str(final_message.get("content", "")))
                )
            for call in calls:
                function = call.get("function", {})
                name = str(function.get("name", ""))
                arguments = function.get("arguments") or {}
                if isinstance(arguments, str):
                    arguments = json.loads(arguments)
                result = execute_tool(name, arguments)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "content": json.dumps(result, default=str),
                    }
                )
        raise AgentLimitError("The agent reached its tool-call limit without a conclusion.")


class OpenAIAgentProvider:
    """Optional OpenAI Responses API adapter with function tools."""

    provider_name = "OPENAI"

    def __init__(self, *, api_key: str, model: str = DEFAULT_OPENAI_AGENT_MODEL) -> None:
        if not api_key.strip():
            raise AgentServiceError("The OpenAI API key is not configured.")
        from openai import OpenAI
        self.model = model
        self._client = OpenAI(api_key=api_key)

    def investigate(self, *, request_text: str, tool_schemas: list[dict[str, Any]], execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]]) -> AgentProviderResult:
        tools = [{"type": "function", "name": item["function"]["name"], "description": item["function"]["description"], "parameters": item["function"]["parameters"], "strict": True} for item in tool_schemas]
        inputs: list[Any] = [{"role": "user", "content": request_text}]
        response_id: str | None = None
        try:
            for _ in range(MAX_AGENT_TOOL_CALLS + 1):
                response = self._client.responses.create(model=self.model, instructions=_AGENT_INSTRUCTIONS + " " + _CONCLUSION_INSTRUCTIONS + "\nConclusion JSON schema: " + _conclusion_schema_text(), input=inputs, tools=tools, store=False)
                response_id = getattr(response, "id", None)
                calls = [item for item in response.output if getattr(item, "type", None) == "function_call"]
                if not calls:
                    return AgentProviderResult(conclusion=_parse_conclusion(response.output_text), response_id=response_id)
                inputs.extend(response.output)
                for call in calls:
                    arguments = json.loads(call.arguments)
                    result = execute_tool(call.name, arguments)
                    inputs.append({"type": "function_call_output", "call_id": call.call_id, "output": json.dumps(result, default=str)})
        except AgentServiceError:
            raise
        except Exception as error:
            raise AIServiceError("The OpenAI agent could not complete the investigation. Check the API key, model, network connection, and API account access.") from error
        raise AgentLimitError("The agent reached its tool-call limit without a conclusion.")


def _next_identifier(connection: sqlite3.Connection, *, table: str, column: str, prefix: str) -> str:
    allowed = {("agent_runs", "run_id", "AGR"), ("agent_tool_calls", "tool_call_id", "AGT"), ("agent_reviews", "review_id", "AGV")}
    if (table, column, prefix) not in allowed:
        raise RuntimeError("Unsupported agent identifier sequence")
    rows = connection.execute(f"SELECT {column} FROM {table} WHERE {column} LIKE ?", (f"{prefix}-%",)).fetchall()
    numbers = [int(row[0].removeprefix(f"{prefix}-")) for row in rows if row[0].removeprefix(f"{prefix}-").isdigit()]
    return f"{prefix}-{max(numbers, default=0) + 1:04d}"


def run_agent_investigation(connection: sqlite3.Connection, *, request_text: str, requested_by: str, synthetic_confirmed: bool, provider: AgentProvider, max_tool_calls: int = MAX_AGENT_TOOL_CALLS) -> tuple[str, AgentConclusion]:
    """Persist and execute a bounded investigation without applying its recommendation."""
    cleaned = validate_synthetic_request(request_text, synthetic_confirmed=synthetic_confirmed)
    _require_fictional_person(connection, requested_by)
    provider_request = cleaned
    referenced_person = resolve_fictional_person_reference(connection, cleaned)
    if referenced_person is not None and str(referenced_person["person_id"]) not in cleaned.upper():
        provider_request = (
            f"{cleaned}\n\nPeopleOps Assurance Lab deterministic fictional-record match: "
            f"{referenced_person['full_name']} = {referenced_person['person_id']}. "
            "Use this ID for read-only investigation tools; do not treat it as a new person."
        )
    if max_tool_calls < 1 or max_tool_calls > MAX_AGENT_TOOL_CALLS:
        raise ValidationError(f"Tool-call limit must be between 1 and {MAX_AGENT_TOOL_CALLS}.")
    run_id = _next_identifier(connection, table="agent_runs", column="run_id", prefix="AGR")
    created_at = utc_now()
    with connection:
        connection.execute("""INSERT INTO agent_runs (run_id, request_text, requested_by, provider, model, status, created_at)
                              VALUES (?, ?, ?, ?, ?, 'RUNNING', ?)""", (run_id, cleaned, requested_by, provider.provider_name, provider.model, created_at))
        record_audit_event(connection, case_id=None, entity_type="AGENT_RUN", entity_id=run_id, action="AGENT_INVESTIGATION_STARTED", actor_id=requested_by, details={"provider": provider.provider_name, "model": provider.model, "max_tool_calls": max_tool_calls})

    call_count = 0
    cache: dict[str, dict[str, Any]] = {}

    def traced_execute(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        if call_count > max_tool_calls:
            raise AgentLimitError("The agent reached its tool-call limit. No action was applied.")
        if tool_name not in TOOL_NAMES:
            raise AgentServiceError("The agent requested a tool outside its allow-list.")
        signature = json.dumps({"tool": tool_name, "arguments": arguments}, sort_keys=True, default=str)
        status = "CACHED" if signature in cache else "COMPLETED"
        try:
            result = cache.get(signature) or execute_read_only_tool(connection, tool_name, arguments)
            cache[signature] = result
        except AgentServiceError as error:
            result = {"error": str(error)}
            status = "ERROR"
        tool_call_id = _next_identifier(connection, table="agent_tool_calls", column="tool_call_id", prefix="AGT")
        with connection:
            connection.execute("""INSERT INTO agent_tool_calls (tool_call_id, run_id, sequence_number, tool_name, arguments_json, result_json, status, created_at)
                                  VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (tool_call_id, run_id, call_count, tool_name, json.dumps(arguments, sort_keys=True, default=str), json.dumps(result, sort_keys=True, default=str), status, utc_now()))
        return result

    try:
        provider_result = provider.investigate(request_text=provider_request, tool_schemas=agent_tool_schemas(), execute_tool=traced_execute)
        conclusion = provider_result.conclusion
        proposed_action = conclusion.recommended_action
        if proposed_action.action_type == "CLOSE_CASE":
            closure_arguments = {"case_id": proposed_action.case_id}
            closure_signature = json.dumps(
                {
                    "tool": "check_case_closure_readiness",
                    "arguments": closure_arguments,
                },
                sort_keys=True,
                default=str,
            )
            closure_result = cache.get(closure_signature) or traced_execute(
                "check_case_closure_readiness", closure_arguments
            )
            readiness = closure_result.get("readiness")
            evidence_used = list(conclusion.evidence_used)
            evidence_used.append(
                f"Deterministic closure-readiness check for {proposed_action.case_id}"
            )
            if not readiness or not readiness.get("eligible"):
                blocker_findings = [
                    f"Closure blocker: {item['message']}"
                    for item in (readiness or {}).get("blockers", [])
                ]
                if not blocker_findings:
                    blocker_findings = [
                        "Closure eligibility could not be verified deterministically."
                    ]
                conclusion = conclusion.model_copy(
                    update={
                        "findings": list(dict.fromkeys(
                            conclusion.findings + blocker_findings
                        ))[:15],
                        "evidence_used": list(dict.fromkeys(evidence_used))[:20],
                        "recommended_action": RecommendedAction(
                            action_type="NO_ACTION",
                            reason=(
                                "PeopleOps Assurance Lab did not permit a closure recommendation because "
                                "the deterministic eligibility check did not pass."
                            ),
                        ),
                    }
                )
            else:
                conclusion = conclusion.model_copy(
                    update={
                        "evidence_used": list(dict.fromkeys(evidence_used))[:20]
                    }
                )
            provider_result = AgentProviderResult(
                conclusion=conclusion,
                response_id=provider_result.response_id,
            )
        completed_at = utc_now()
        with connection:
            connection.execute("UPDATE agent_runs SET status = 'COMPLETED', conclusion_json = ?, completed_at = ? WHERE run_id = ?", (provider_result.conclusion.model_dump_json(), completed_at, run_id))
            record_audit_event(connection, case_id=None, entity_type="AGENT_RUN", entity_id=run_id, action="AGENT_INVESTIGATION_COMPLETED", actor_id=requested_by, details={"provider": provider.provider_name, "model": provider.model, "tool_calls": call_count, "recommended_action": provider_result.conclusion.recommended_action.action_type})
        return run_id, provider_result.conclusion
    except Exception as error:
        safe_error = str(error) if isinstance(error, (AgentServiceError, AIServiceError)) else "The investigation failed safely. No action was applied."
        with connection:
            connection.execute("UPDATE agent_runs SET status = 'ERROR', error_message = ?, completed_at = ? WHERE run_id = ?", (safe_error, utc_now(), run_id))
            record_audit_event(connection, case_id=None, entity_type="AGENT_RUN", entity_id=run_id, action="AGENT_INVESTIGATION_FAILED", actor_id=requested_by, details={"provider": provider.provider_name, "tool_calls": call_count})
        if isinstance(error, (AgentServiceError, AIServiceError)):
            raise
        raise AgentServiceError(safe_error) from error


def load_agent_run(connection: sqlite3.Connection, run_id: str) -> AgentConclusion:
    row = connection.execute("SELECT status, conclusion_json FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None or row["status"] != "COMPLETED" or not row["conclusion_json"]:
        raise ValidationError("A completed agent investigation was not found.")
    return AgentConclusion.model_validate_json(row["conclusion_json"])


def list_agent_activity(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows(connection, """SELECT r.run_id, r.created_at, r.provider, r.model, r.status, r.requested_by,
              v.decision, v.reviewer_id, v.result_entity_type, v.result_entity_id, v.reviewed_at
              FROM agent_runs r LEFT JOIN agent_reviews v ON v.run_id = r.run_id
              ORDER BY r.created_at DESC, r.run_id DESC""")


def list_agent_tool_calls(connection: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    return _rows(connection, """SELECT sequence_number, tool_name, arguments_json, result_json, status, created_at
              FROM agent_tool_calls WHERE run_id = ? ORDER BY sequence_number""", (run_id,))


def review_agent_run(connection: sqlite3.Connection, *, run_id: str, reviewer_id: str, decision: Literal["APPLIED", "REJECTED"], review_note: str, approved_action: RecommendedAction | None = None) -> tuple[str | None, str | None]:
    """Record a human decision and, when approved, apply exactly one limited action."""
    conclusion = load_agent_run(connection, run_id)
    _require_fictional_person(connection, reviewer_id)
    if connection.execute("SELECT 1 FROM agent_reviews WHERE run_id = ?", (run_id,)).fetchone():
        raise ValidationError("This agent investigation has already been reviewed.")
    note = review_note.strip()
    if not note:
        raise ValidationError("Human review note is required.")
    if decision not in {"APPLIED", "REJECTED"}:
        raise ValidationError("Agent review decision is invalid.")
    result_type: str | None = None
    result_id: str | None = None
    action = approved_action or conclusion.recommended_action
    if decision == "APPLIED":
        if action.action_type == "NO_ACTION":
            raise ValidationError("There is no proposed action to apply. Record a rejection instead.")
        if action.action_type == "CREATE_CASE":
            result_type = "CASE"
            result_id = create_case(connection, case_type=action.case_type or "", title=action.title or "", subject_person_id=action.subject_person_id or "", risk_level=action.risk_level or "", owner_id=action.owner_id or "", effective_date=action.due_date or date.today(), actor_id=reviewer_id)
        elif action.action_type == "ADD_TASK":
            result_type = "TASK"
            result_id = add_task(connection, case_id=action.case_id or "", title=action.title or "", owner_id=action.owner_id or "", due_date=action.due_date or date.today(), actor_id=reviewer_id)
        elif action.action_type == "ADD_EXCEPTION":
            result_type = "EXCEPTION"
            result_id = add_exception(connection, case_id=action.case_id or "", category=action.category or "", description=action.description or "", severity=action.risk_level or "", owner_id=action.owner_id or "", due_date=action.due_date or date.today(), actor_id=reviewer_id)
        elif action.action_type == "ADD_NOTE":
            result_type = "CASE_NOTE"
            result_id = add_case_note(connection, case_id=action.case_id or "", note=action.note or "", actor_id=reviewer_id)
        elif action.action_type == "CLOSE_CASE":
            result_type = "CASE_STATUS"
            result_id = action.case_id
            change_case_status(
                connection,
                case_id=action.case_id or "",
                new_status="CLOSED",
                actor_id=reviewer_id,
            )
    review_id = _next_identifier(connection, table="agent_reviews", column="review_id", prefix="AGV")
    with connection:
        connection.execute("""INSERT INTO agent_reviews (review_id, run_id, reviewer_id, decision, review_note, approved_action_json, result_entity_type, result_entity_id, reviewed_at)
                              VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (review_id, run_id, reviewer_id, decision, note, action.model_dump_json() if decision == "APPLIED" else None, result_type, result_id, utc_now()))
        audit_case_id = (
            action.case_id if decision == "APPLIED" and action.case_id
            else result_id if decision == "APPLIED" and result_type == "CASE"
            else None
        )
        record_audit_event(connection, case_id=audit_case_id, entity_type="AGENT_REVIEW", entity_id=review_id, action="AGENT_RECOMMENDATION_APPLIED" if decision == "APPLIED" else "AGENT_RECOMMENDATION_REJECTED", actor_id=reviewer_id, details={"run_id": run_id, "action_type": action.action_type, "result_entity_type": result_type, "result_entity_id": result_id})
    return result_type, result_id
