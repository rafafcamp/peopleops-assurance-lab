"""Case-specific workforce compliance evidence for the shared workspace."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from opsguard.capacity_service import get_capacity_case_evidence
from opsguard.database import connect
from opsguard.ui.helpers import humanize


def _open_capacity_investigation(run_id: str, reconciliation_id: str) -> None:
    st.session_state["capacity_area"] = "Investigate and report"
    st.session_state["capacity_selected_run"] = run_id
    st.session_state["capacity_selected_reconciliation"] = reconciliation_id


def render_capacity_case_panel(*, case_id: str) -> None:
    """Render the reconciliation source and correction evidence attached to a case."""
    st.subheader("Workforce compliance evidence")
    with connect() as database:
        evidence = get_capacity_case_evidence(database, case_id=case_id)
    if evidence is None:
        st.error(
            "This case is not linked to a workforce reconciliation record. It cannot be "
            "closed until the data relationship is repaired."
        )
        return

    record = evidence["reconciliation"]
    corrections = evidence["corrections"]
    with st.container(border=True):
        st.write(f"**Reconciliation:** {record['reconciliation_id']}")
        st.write(f"**Result:** {humanize(record['discrepancy_type'])}")
        st.write(f"**Reporting period:** {record['reporting_period']}")
        st.write(
            f"**Hours:** expected {record['expected_hours'] if record['expected_hours'] is not None else 'Not available'}; "
            f"reported {record['reported_hours'] if record['reported_hours'] is not None else 'Not available'}; "
            f"difference {record['variance_hours'] if record['variance_hours'] is not None else 'Not available'}"
        )
        st.write(
            f"**Synthetic sources:** {record['expected_batch_id']} — {record['expected_file']}; "
            f"{record['reported_batch_id']} — {record['reported_file']}"
        )
        st.caption(
            "All hourly rates and financial estimates in this workflow are fictional."
        )

    if corrections:
        latest = corrections[0]
        st.success(
            f"Correction {latest['correction_id']} confirmed — "
            f"{humanize(latest['resolution_type'])}."
        )
        st.write(f"**Recorded evidence:** {latest['evidence']}")
        st.write(f"**Confirmed/canonical hours:** {latest['corrected_hours']}")
        st.write(f"**Recovered hours:** {latest['recovered_hours']}")
        st.dataframe(
            pd.DataFrame(corrections), hide_index=True, width="stretch"
        )
    else:
        st.warning(
            "No confirmed correction evidence is attached. Investigate the discrepancy "
            "before attempting to close the case."
        )

    if st.button(
        "Open this discrepancy in Workforce compliance",
        icon=":material/open_in_new:",
        key=f"open_capacity_evidence_{case_id}",
    ):
        _open_capacity_investigation(record["run_id"], record["reconciliation_id"])
        st.switch_page("app_pages/capacity_compliance.py")
