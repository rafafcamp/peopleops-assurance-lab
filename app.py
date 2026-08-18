"""Accessible multi-page entry point for PeopleOps Assurance Lab."""

import streamlit as st

from opsguard.database import connect, initialize_database
from opsguard.lifecycle_service import seed_lifecycle_items
from opsguard.synthetic_data import FICTIONAL_NOTICE, seed_synthetic_data


st.set_page_config(
    page_title="PeopleOps Assurance Lab",
    page_icon=":material/security:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# These focused overrides are required by the project's low-vision accessibility brief.
st.html(
    """
    <style>
    html, body, [class*="st-"] { font-size: 18px; }
    h1 { font-size: 2.4rem !important; }
    h2 { font-size: 1.7rem !important; }
    button:focus, input:focus, select:focus, a:focus {
        outline: 4px solid #FFBF47 !important;
        outline-offset: 2px;
    }
    button { min-height: 44px; }
    p, label, [data-testid="stCaptionContainer"] { line-height: 1.55; }
    [data-testid="stDataFrame"] { max-width: 100%; }
    [data-testid="stMetric"] {
        border: 2px solid #1F2937;
        border-radius: 0.5rem;
        padding: 1rem;
    }
    </style>
    """
)

initialize_database()
with connect() as database:
    seed_synthetic_data(database)
    seed_lifecycle_items(database)

page = st.navigation(
    {
        "": [
            st.Page("app_pages/overview.py", title="Overview", icon=":material/home:"),
            st.Page(
                "app_pages/employee_lifecycle.py",
                title="Employee lifecycle",
                icon=":material/badge:",
            ),
            st.Page(
                "app_pages/case_workspace.py",
                title="Case workspace",
                icon=":material/work:",
            ),
            st.Page(
                "app_pages/management_reporting.py",
                title="Management reporting",
                icon=":material/monitoring:",
            ),
            st.Page(
                "app_pages/audit_history.py",
                title="Audit history",
                icon=":material/history:",
            ),
        ],
        "Additional workflow": [
            st.Page(
                "app_pages/capacity_compliance.py",
                title="Workforce compliance",
                icon=":material/receipt_long:",
            ),
        ],
        "AI workspace": [
            st.Page(
                "app_pages/operations_agent.py",
                title="Investigate records",
                icon=":material/search_insights:",
            ),
            st.Page(
                "app_pages/ai_workspace.py",
                title="Create case proposal",
                icon=":material/edit_note:",
            ),
        ],
    },
    position="top",
)

st.title("PeopleOps Assurance Lab")
st.caption("Human-controlled lifecycle, workforce compliance, and AI-assisted operations")
st.warning(f"FICTIONAL DEMONSTRATION: {FICTIONAL_NOTICE}")
page.run()
