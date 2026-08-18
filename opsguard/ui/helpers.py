"""Small presentation helpers shared by PeopleOps Assurance Lab pages."""

from __future__ import annotations

from typing import Any

import streamlit as st


def humanize(value: str) -> str:
    """Turn a stored value such as IN_PROGRESS into readable text."""
    return value.replace("_", " ").title()


def person_labels(people: list[dict[str, Any]]) -> dict[str, str]:
    """Map internal fictional IDs to clear selection labels."""
    return {
        person["person_id"]: (
            f'{person["full_name"]} — {humanize(person["role"])} '
            f'({person["person_id"]})'
        )
        for person in people
    }


def set_flash(message: str, level: str = "success") -> None:
    """Keep one result message visible across a Streamlit rerun."""
    st.session_state["opsguard_flash"] = {"message": message, "level": level}


def show_flash() -> None:
    """Display and then clear the most recent action result."""
    flash = st.session_state.pop("opsguard_flash", None)
    if not flash:
        return
    if flash["level"] == "error":
        st.error(flash["message"])
    else:
        st.success(flash["message"])

