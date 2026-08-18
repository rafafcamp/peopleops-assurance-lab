from opsguard.audit_service import list_audit_events
from opsguard.case_service import list_cases
from opsguard.reporting_service import build_management_report
from opsguard.workflow_labels import case_reference_label, case_workflow_label


def test_business_labels_distinguish_shared_case_workflows():
    assert case_workflow_label(
        "EMPLOYEE_LIFECYCLE", lifecycle_event_type="ONBOARDING"
    ) == "Employee lifecycle — Onboarding"
    assert case_workflow_label(
        "EMPLOYEE_LIFECYCLE", lifecycle_event_type="OFFBOARDING"
    ) == "Employee lifecycle — Offboarding"
    assert case_workflow_label(
        "CAPACITY_COMPLIANCE", discrepancy_type="UNDERREPORTED"
    ) == "Workforce compliance — Underreported"
    assert case_workflow_label("DATA_QUALITY") == "Data Quality"


def test_case_lists_and_audit_rows_include_workflow_identity(populated_database):
    cases = list_cases(populated_database)
    onboarding = next(row for row in cases if row["case_id"] == "CASE-0001")
    assert onboarding["lifecycle_event_type"] == "ONBOARDING"
    assert "Employee lifecycle — Onboarding" in case_reference_label(onboarding)

    events = list_audit_events(populated_database, case_id="CASE-0001")
    assert events
    assert all(
        row["workflow_label"] == "Employee lifecycle — Onboarding" for row in events
    )


def test_management_rows_have_readable_workflow_labels(populated_database):
    report = build_management_report(populated_database, as_of="2026-08-12")
    labels = {row["workflow_label"] for row in report["case_details"]}
    assert "Employee lifecycle — Onboarding" in labels
    assert "Employee lifecycle — Offboarding" in labels
    assert all("workflow_label" in row for row in report["audit_history"])
