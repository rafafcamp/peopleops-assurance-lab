"""Consistent business labels for cases shared by multiple PeopleOps Assurance Lab workflows."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def _humanize(value: str) -> str:
    return value.replace("_", " ").title()


def case_workflow_label(
    case_type: str | None,
    *,
    lifecycle_event_type: str | None = None,
    discrepancy_type: str | None = None,
) -> str:
    """Return a plain-language workflow and subtype without changing its case ID."""
    if case_type == "EMPLOYEE_LIFECYCLE":
        subtype = _humanize(lifecycle_event_type) if lifecycle_event_type else "Lifecycle case"
        return f"Employee lifecycle — {subtype}"
    if case_type == "CAPACITY_COMPLIANCE":
        subtype = _humanize(discrepancy_type) if discrepancy_type else "Discrepancy"
        return f"Workforce compliance — {subtype}"
    if case_type:
        return _humanize(case_type)
    return "Application-wide event"


def workflow_label_for_case(case: Mapping[str, Any]) -> str:
    """Build a workflow label from a case-like database or report row."""
    return case_workflow_label(
        case.get("case_type"),
        lifecycle_event_type=case.get("lifecycle_event_type") or case.get("event_type"),
        discrepancy_type=case.get("discrepancy_type"),
    )


def case_reference_label(case: Mapping[str, Any]) -> str:
    """Return the standard label used by mixed-workflow case selectors."""
    return f'{case["case_id"]} · {workflow_label_for_case(case)} · {case["title"]}'
