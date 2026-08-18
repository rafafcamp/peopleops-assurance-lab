from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_application_shell_opens_without_errors():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)

    assert not app.exception
    assert app.title[0].value == "PeopleOps Assurance Lab"
    assert app.header[0].value == "Operational overview"
    assert app.caption[0].value == (
        "Human-controlled lifecycle, workforce compliance, and AI-assisted operations"
    )
    button_labels = [button.label for button in app.button]
    assert "Open employee lifecycle" in button_labels
    assert "Open workforce compliance" in button_labels


def test_employee_lifecycle_page_opens_without_errors():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/employee_lifecycle.py").run(timeout=15)

    assert not app.exception
    assert app.header[0].value == "Employee lifecycle"
    assert any(item.value == "Primary PeopleOps Assurance Lab workflow" for item in app.caption)
    assert any(metric.label == "Open lifecycle cases" for metric in app.metric)
    assert any(button.label.startswith("Open ") and "Case workspace" in button.label for button in app.button)


def test_employee_lifecycle_can_prepare_a_new_fictional_employee():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/employee_lifecycle.py").run(timeout=15)
    area = next(item for item in app.segmented_control if item.label == "Lifecycle area")
    area.set_value("Create lifecycle case")
    app.run(timeout=15)

    source = next(item for item in app.segmented_control if item.label == "Employee source")
    source.set_value("New fictional employee")
    app.run(timeout=15)

    assert not app.exception
    assert any(item.label == "Fictional employee full name" for item in app.text_input)
    assert any(item.label == "Fictional manager" for item in app.selectbox)
    assert any(item.label == "Fictional team" for item in app.selectbox)
    assert any(item.label == "Fictional location" for item in app.selectbox)


def test_case_workspace_page_opens_without_errors():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/case_workspace.py").run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "Case workspace"
    assert any(item.value == "Closure readiness" for item in app.subheader)
    assert any(metric.label == "Open tasks" for metric in app.metric)
    assert any(
        button.label.startswith("Ask agent to ") for button in app.button
    )


def test_created_case_handoff_is_clear_and_actionable():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.session_state["case_creation_handoff"] = {
        "case_id": "CASE-0099",
        "title": "Synthetic handoff test",
    }
    app.switch_page("app_pages/case_workspace.py").run(timeout=20)

    assert not app.exception
    assert any(
        item.value == "Case created — continue with its controls"
        for item in app.subheader
    )
    assert any(
        button.label == "Open and manage this case" for button in app.button
    )


def test_lifecycle_case_is_processed_inside_case_workspace():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.session_state["selected_case_id"] = "CASE-0024"
    app.switch_page("app_pages/case_workspace.py").run(timeout=20)

    assert not app.exception
    area = next(item for item in app.segmented_control if item.label == "Case area")
    assert "Lifecycle controls" in area.options
    area.set_value("Lifecycle controls")
    app.run(timeout=20)

    assert not app.exception
    assert any(subheader.value == "Lifecycle controls" for subheader in app.subheader)
    assert any(metric.label == "Required items complete" for metric in app.metric)
    assert any(input_item.label == "Lifecycle control date" for input_item in app.date_input)
    assert not any(item.label == "Control item to update" for item in app.selectbox)
    update_buttons = [
        button.label for button in app.button if button.label.startswith("Update ")
    ]
    assert len(update_buttons) == 4
    assert any("Standard laptop" in label for label in update_buttons)
    assert any("Core operations application" in label for label in update_buttons)
    assert any("Building access badge" in label for label in update_buttons)
    assert any("Market-data subscription" in label for label in update_buttons)


def test_audit_history_page_opens_without_errors():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/audit_history.py").run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "Audit history"


def test_management_reporting_page_opens_without_errors():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/management_reporting.py").run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "Management reporting"
    assert any(metric.label == "SLA compliance" for metric in app.metric)
    assert app.download_button[0].label == "Download management report (.xlsx)"


def test_capacity_compliance_page_opens_without_errors():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/capacity_compliance.py").run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "Workforce compliance — capacity and timecards"
    assert any("Secondary workflow" in item.value for item in app.caption)
    assert app.segmented_control[0].value == "Upload files"


def test_ai_workspace_opens_with_or_without_local_api_configuration():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/ai_workspace.py").run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "AI workspace — create a case proposal"
    assert app.segmented_control[0].value == "Offline demonstration"
    assert "Groq API" in app.segmented_control[0].options
    assert "Local Ollama" not in app.segmented_control[0].options
    assert any("free deterministic drafting" in item.value for item in app.info)
    generate_button = next(
        button for button in app.button if button.label == "Generate proposal for review"
    )
    assert generate_button.disabled is False
    status_text = " ".join(
        [info.value for info in app.info] + [success.value for success in app.success]
    )
    assert "replace-with-your-local-api-key" not in status_text


def test_ai_workspace_explains_and_routes_an_existing_case_request():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.session_state["ai_existing_case_route"] = {
        "case_id": "CASE-0058",
        "case_title": "Onboarding Proposal for Nina Calder",
        "case_status": "OPEN",
        "workflow_label": "Employee lifecycle — Onboarding",
        "subject_person_id": "EMP-042",
        "subject_name": "Nina Calder",
        "action": "CLOSE",
    }
    app.switch_page("app_pages/ai_workspace.py").run(timeout=20)

    assert not app.exception
    assert any(
        item.value == "Existing case found — no duplicate proposal created"
        for item in app.subheader
    )
    assert any(
        button.label == "Open CASE-0058 in Case workspace" for button in app.button
    )
    assert any(
        "blocks closure" in item.value for item in app.info
    )


def test_ai_proposal_review_offers_new_fictional_employee_fields():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.session_state["ai_review_request_id"] = "AIR-UI-TEST"
    app.session_state["ai_review_proposal"] = {
        "case_type": "EMPLOYEE_LIFECYCLE",
        "lifecycle_event_type": "ONBOARDING",
        "subject_strategy": "NEW_EMPLOYEE",
        "new_employee_name": "Nina Calder",
        "new_employee_team": "Operations",
        "new_employee_location": "São Paulo",
        "title": "Onboarding control review — new fictional employee",
        "subject_person_id": None,
        "owner_id": "OPS-001",
        "risk_level": "MEDIUM",
        "effective_date": "2026-08-24",
        "missing_information": [],
        "recommended_validation_tools": ["lifecycle_control_check"],
        "detected_risks": ["Provisioning evidence requires human review."],
        "recommended_resolution_steps": ["Verify the fictional employee details."],
        "escalation_message_draft": "Draft only.",
        "management_summary": "A fictional onboarding proposal requires review.",
        "assumptions": ["All details are synthetic."],
    }
    app.switch_page("app_pages/ai_workspace.py").run(timeout=20)
    source = next(item for item in app.segmented_control if item.label == "Case subject")

    assert not app.exception
    assert source.value == "New fictional employee"
    assert any(item.label == "New fictional employee full name" for item in app.text_input)
    name = next(
        item for item in app.text_input if item.label == "New fictional employee full name"
    )
    assert name.value == "Nina Calder"
    assert any(
        item.label == "New employee's fictional manager" for item in app.selectbox
    )
    assert any(item.label == "New employee's fictional team" for item in app.selectbox)
    assert any(item.label == "New employee's fictional location" for item in app.selectbox)


def test_operations_agent_opens_in_free_offline_mode():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/operations_agent.py").run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "AI workspace — investigate records"
    assert app.segmented_control[0].value == "Offline demonstration"
    assert "Groq API" in app.segmented_control[0].options
    assert "Local Ollama" not in app.segmented_control[0].options
    assert any("free scripted demonstration" in item.value for item in app.info)


def test_agent_recommendation_is_readable_and_editable_without_raw_json():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.switch_page("app_pages/operations_agent.py").run(timeout=20)
    app.session_state["agent_run_id"] = "AGR-UI-TEST"
    app.session_state["agent_conclusion"] = {
        "executive_summary": "A bounded fictional investigation was completed.",
        "findings": ["Four overdue control items were found."],
        "evidence_used": ["Case CASE-0024 deadline evidence"],
        "missing_evidence": [],
        "risk_level": "HIGH",
        "recommended_action": {
            "action_type": "ADD_NOTE",
            "reason": "Preserve the investigation finding without changing a control decision.",
            "case_id": "CASE-0024",
            "note": "Agent investigation identified four overdue control items.",
        },
        "confidence_note": "The conclusion is limited to available fictional evidence.",
    }
    app.run(timeout=20)

    assert not app.exception
    markdown = " ".join(item.value for item in app.markdown)
    assert "Recommended action: Add an investigation note" in markdown
    assert "Case:" in markdown
    assert "Effect if approved:" in markdown
    assert any(item.label == "Proposed note — editable" for item in app.text_area)
    assert not app.json


def test_agent_closure_recommendation_requires_explicit_human_confirmation():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    app = AppTest.from_file(app_path).run(timeout=15)
    app.session_state["agent_run_id"] = "AGR-CLOSURE-UI"
    app.session_state["agent_conclusion"] = {
        "executive_summary": "Every deterministic closure requirement passed.",
        "findings": ["No closure blocker was found."],
        "evidence_used": ["Deterministic closure-readiness check for CASE-0058"],
        "missing_evidence": [],
        "risk_level": "LOW",
        "recommended_action": {
            "action_type": "CLOSE_CASE",
            "reason": "All deterministic closure checks passed.",
            "case_id": "CASE-0058",
        },
        "confidence_note": "A human must still approve the status change.",
    }
    app.switch_page("app_pages/operations_agent.py").run(timeout=20)

    assert not app.exception
    markdown = " ".join(item.value for item in app.markdown)
    assert "Recommended action: Recommend case closure" in markdown
    assert any(item.label == "Case to close" for item in app.text_input)
    assert any(
        item.label == "I reviewed the evidence and explicitly approve closing CASE-0058."
        for item in app.checkbox
    )
