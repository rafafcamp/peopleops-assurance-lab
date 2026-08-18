from datetime import date

import pytest
from pydantic import ValidationError as PydanticValidationError

from opsguard.ai_service import (
    AIRefusalError,
    AIServiceError,
    CaseProposal,
    ExistingCaseRequestError,
    OfflineDemoProposalProvider,
    GroqProposalProvider,
    ProviderResult,
    build_fictional_context,
    extract_new_employee_details,
    generate_proposal,
    list_ai_activity,
    normalize_proposal_for_request,
    resolve_request_date,
    resolve_review_missing_information,
    route_existing_case_request,
    review_proposal,
    validate_proposal,
    validate_synthetic_request,
)
from opsguard.case_service import ValidationError
from opsguard.lifecycle_service import create_fictional_employee_onboarding


def proposal(**overrides):
    values = {
        "case_type": "GENERAL_OPERATIONS",
        "title": "Review fictional access evidence",
        "subject_person_id": "EMP-001",
        "owner_id": "OPS-001",
        "risk_level": "HIGH",
        "effective_date": date(2026, 8, 20),
        "missing_information": [],
        "recommended_validation_tools": ["approval_evidence_check"],
        "detected_risks": ["Approval evidence is not attached."],
        "recommended_resolution_steps": ["Ask the fictional manager for evidence."],
        "escalation_message_draft": "Draft only: please provide fictional evidence.",
        "management_summary": "A fictional access review needs human attention.",
        "assumptions": ["The request refers to synthetic records."],
    }
    values.update(overrides)
    return CaseProposal(**values)


class FakeProvider:
    model = "fake-structured-model"

    def __init__(self, result=None, error=None):
        self.result = result or ProviderResult(proposal=proposal(), response_id="resp-test")
        self.error = error
        self.context = None

    def propose(self, *, request_text, fictional_context):
        self.context = fictional_context
        if self.error:
            raise self.error
        return self.result


def test_offline_draft_uses_only_explicit_fictional_fields(populated_database):
    provider = OfflineDemoProposalProvider()

    result = provider.propose(
        request_text=(
            "Fictional EMP-001 is leaving on 2026-08-20. Check missing approval "
            "evidence and access removal."
        ),
        fictional_context=build_fictional_context(populated_database),
    )

    generated = result.proposal
    assert generated.case_type == "EMPLOYEE_LIFECYCLE"
    assert generated.lifecycle_event_type == "OFFBOARDING"
    assert generated.subject_person_id == "EMP-001"
    assert generated.owner_id is None
    assert generated.effective_date == date(2026, 8, 20)
    assert generated.risk_level == "HIGH"
    assert "lifecycle_control_check" in generated.recommended_validation_tools
    assert any("operations owner" in item for item in generated.missing_information)
    assert "deterministic keyword routing" in generated.assumptions[0]


def test_offline_draft_does_not_accept_an_unknown_identifier(populated_database):
    result = OfflineDemoProposalProvider().propose(
        request_text="Review fictional EMP-999 on 2026-08-20.",
        fictional_context=build_fictional_context(populated_database),
    )

    assert result.proposal.subject_person_id is None
    assert any("fictional employee" in item for item in result.proposal.missing_information)


@pytest.mark.parametrize(
    ("request_text", "event_type", "expected"),
    [
        ("The new hire starts next Monday.", "ONBOARDING", date(2026, 8, 17)),
        ("The new hire starts next week.", "ONBOARDING", date(2026, 8, 17)),
        ("The employee leaves next week.", "OFFBOARDING", date(2026, 8, 21)),
        ("The new hire starts two weeks from now.", "ONBOARDING", date(2026, 8, 24)),
        ("The employee leaves in 2 weeks.", "OFFBOARDING", date(2026, 8, 28)),
    ],
)
def test_relative_dates_use_predictable_lifecycle_business_days(
    request_text, event_type, expected
):
    resolved, explanation = resolve_request_date(
        request_text,
        lifecycle_event_type=event_type,
        reference_date=date(2026, 8, 15),
    )

    assert resolved == expected
    assert expected.isoformat() in explanation


def test_new_hire_request_is_normalized_into_prefilled_review_fields():
    request_text = (
        "Create an onboarding proposal for a new fictional employee named Nina Calder, "
        "joining Operations next Monday in São Paulo."
    )
    details = extract_new_employee_details(request_text)
    normalized = normalize_proposal_for_request(
        proposal(
            case_type="EMPLOYEE_LIFECYCLE",
            lifecycle_event_type="ONBOARDING",
            subject_person_id=None,
            effective_date=None,
            missing_information=["subject_person_id", "effective_date"],
        ),
        request_text,
        reference_date=date(2026, 8, 15),
    )

    assert details == {
        "is_new_employee": True,
        "name": "Nina Calder",
        "team": "Operations",
        "location": "São Paulo",
    }
    assert normalized.subject_strategy == "NEW_EMPLOYEE"
    assert normalized.subject_person_id is None
    assert normalized.new_employee_name == "Nina Calder"
    assert normalized.new_employee_team == "Operations"
    assert normalized.new_employee_location == "São Paulo"
    assert normalized.effective_date == date(2026, 8, 17)
    assert normalized.missing_information == [
        "Select the new employee's fictional manager."
    ]

    resolved = resolve_review_missing_information(
        normalized.missing_information,
        subject_strategy="NEW_EMPLOYEE",
        subject_person_id=None,
        new_employee_name=normalized.new_employee_name,
        new_manager_id="MGR-001",
        new_employee_team=normalized.new_employee_team,
        new_employee_location=normalized.new_employee_location,
        owner_id=normalized.owner_id,
        effective_date=normalized.effective_date,
        lifecycle_event_type=normalized.lifecycle_event_type,
        case_type=normalized.case_type,
    )
    assert resolved == []


def test_existing_subject_cleanup_removes_all_stale_new_employee_field_names():
    resolved = resolve_review_missing_information(
        [
            "new_employee_name",
            "new_employee_team",
            "new_employee_location",
            "new_manager_id",
            "Attach the signed authorization evidence.",
        ],
        subject_strategy="EXISTING_PERSON",
        subject_person_id="EMP-042",
        new_employee_name=None,
        new_manager_id=None,
        new_employee_team=None,
        new_employee_location=None,
        owner_id="OPS-001",
        effective_date=date(2026, 8, 17),
        lifecycle_event_type="ONBOARDING",
        case_type="EMPLOYEE_LIFECYCLE",
    )

    assert resolved == ["Attach the signed authorization evidence."]


def test_existing_case_closure_request_is_routed_without_calling_ai(populated_database):
    person_id, case_id = create_fictional_employee_onboarding(
        populated_database,
        full_name="Nina Calder",
        team="Operations",
        location="São Paulo",
        manager_id="MGR-001",
        owner_id="OPS-001",
        effective_date=date(2026, 8, 17),
        risk_level="LOW",
        actor_id="OPS-001",
        title="Onboarding Proposal for Nina Calder",
    )
    provider = FakeProvider()

    route = route_existing_case_request(
        populated_database,
        "Nina Calder's onboarding is complete; can you close her case?",
    )
    assert route is not None
    assert (route.case_id, route.subject_person_id, route.action) == (
        case_id,
        person_id,
        "CLOSE",
    )

    with pytest.raises(ExistingCaseRequestError) as captured:
        generate_proposal(
            populated_database,
            request_text="Nina Calder's onboarding is complete; can you close her case?",
            requested_by="OPS-001",
            synthetic_confirmed=True,
            provider=provider,
        )

    assert captured.value.route.case_id == case_id
    assert provider.context is None
    assert populated_database.execute("SELECT COUNT(*) FROM ai_requests").fetchone()[0] == 0


def test_unmatched_existing_case_action_does_not_become_a_new_case_proposal(
    populated_database,
):
    provider = FakeProvider()

    with pytest.raises(ValidationError, match="could not match one"):
        generate_proposal(
            populated_database,
            request_text="Close the onboarding case for Unknown Fictional Person.",
            requested_by="OPS-001",
            synthetic_confirmed=True,
            provider=provider,
        )

    assert provider.context is None
    assert populated_database.execute("SELECT COUNT(*) FROM ai_requests").fetchone()[0] == 0


def test_named_existing_person_is_reconciled_after_provider_output(populated_database):
    person_id, _ = create_fictional_employee_onboarding(
        populated_database,
        full_name="Nina Calder",
        team="Operations",
        location="São Paulo",
        manager_id="MGR-001",
        owner_id="OPS-001",
        effective_date=date(2026, 8, 17),
        risk_level="LOW",
        actor_id="OPS-001",
    )
    provider = FakeProvider(
        result=ProviderResult(
            proposal=proposal(
                subject_person_id=None,
                missing_information=["subject_person_id"],
            )
        )
    )

    _, generated = generate_proposal(
        populated_database,
        request_text="Create a fictional compliance review case for Nina Calder.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=provider,
    )

    assert generated.subject_person_id == person_id
    assert not any("subject" in item.casefold() for item in generated.missing_information)


def test_groq_draft_parses_the_same_strict_proposal_schema(populated_database):
    expected = proposal()

    class FakeGroq(GroqProposalProvider):
        def __init__(self):
            super().__init__(api_key="test-groq-key", model="hosted-test")
            self.messages_seen = None

        def _chat(self, messages):
            self.messages_seen = messages
            return {"content": expected.model_dump_json()}

    provider = FakeGroq()
    result = provider.propose(
        request_text="Review fictional EMP-001.",
        fictional_context=build_fictional_context(populated_database),
    )

    assert result.proposal == expected
    assert provider.model == "groq/hosted-test"
    assert "FICTIONAL CONTEXT" in provider.messages_seen[1]["content"]


def test_groq_draft_rejects_invalid_structured_output():
    class FakeGroq(GroqProposalProvider):
        def _chat(self, messages):
            return {"content": '{"title":"incomplete"}'}

    provider = FakeGroq(api_key="test-groq-key", model="hosted-test")
    with pytest.raises(AIServiceError, match="invalid structured proposal"):
        provider.propose(request_text="Review EMP-001", fictional_context="fictional")


def test_groq_draft_requires_a_key():
    with pytest.raises(AIServiceError, match="Groq API key"):
        GroqProposalProvider(api_key=" ")


def test_structured_proposal_rejects_unknown_fields_and_values():
    with pytest.raises(PydanticValidationError):
        proposal(risk_level="EXTREME")
    with pytest.raises(PydanticValidationError):
        CaseProposal(**proposal().model_dump(), invented_approval=True)


def test_synthetic_gate_rejects_real_looking_email_and_missing_confirmation():
    with pytest.raises(ValidationError, match="synthetic data"):
        validate_synthetic_request("Review EMP-001", synthetic_confirmed=False)
    with pytest.raises(ValidationError, match="example.test"):
        validate_synthetic_request(
            "Contact a.person@real-company.com", synthetic_confirmed=True
        )
    assert validate_synthetic_request(
        "Contact employee001@example.test", synthetic_confirmed=True
    )


def test_generation_persists_and_audits_but_does_not_create_case(populated_database):
    initial_cases = populated_database.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    provider = FakeProvider()

    request_id, generated = generate_proposal(
        populated_database,
        request_text="Review fictional employee EMP-001 access evidence.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=provider,
    )

    assert request_id == "AIR-0001"
    assert generated.title == proposal().title
    assert "EMP-001" in provider.context
    assert populated_database.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == initial_cases
    saved = populated_database.execute(
        "SELECT status, response_id, proposal_json FROM ai_requests WHERE request_id = ?",
        (request_id,),
    ).fetchone()
    assert tuple(saved[:2]) == ("COMPLETED", "resp-test")
    assert "OPENAI_API_KEY" not in saved["proposal_json"]
    audit = populated_database.execute(
        "SELECT action, details FROM audit_events WHERE entity_id = ?", (request_id,)
    ).fetchone()
    assert audit["action"] == "AI_PROPOSAL_GENERATED"
    assert "resp-test" not in audit["details"]


@pytest.mark.parametrize(
    ("error", "status", "action"),
    [
        (AIRefusalError("safe refusal"), "REFUSED", "AI_REQUEST_REFUSED"),
        (AIServiceError("safe failure"), "ERROR", "AI_REQUEST_FAILED"),
    ],
)
def test_refusal_and_failure_are_safely_recorded(
    populated_database, error, status, action
):
    with pytest.raises(type(error)):
        generate_proposal(
            populated_database,
            request_text="Review synthetic EMP-001.",
            requested_by="OPS-001",
            synthetic_confirmed=True,
            provider=FakeProvider(error=error),
        )
    row = populated_database.execute(
        "SELECT status, proposal_json FROM ai_requests"
    ).fetchone()
    assert tuple(row) == (status, None)
    assert populated_database.execute(
        "SELECT action FROM audit_events WHERE entity_type = 'AI_REQUEST'"
    ).fetchone()[0] == action


def test_deterministic_validation_flags_missing_or_unknown_ids(populated_database):
    blockers = validate_proposal(
        populated_database,
        proposal(
            subject_person_id="REAL-999",
            owner_id="MGR-001",
            effective_date=None,
            recommended_validation_tools=[],
            missing_information=["Approval evidence is missing."],
        ),
    )
    assert any("subject person ID" in item for item in blockers)
    assert any("operations owner" in item for item in blockers)
    assert any("effective date" in item for item in blockers)
    assert any("deterministic validation" in item for item in blockers)


def test_lifecycle_validation_requires_event_type(populated_database):
    blockers = validate_proposal(
        populated_database,
        proposal(case_type="EMPLOYEE_LIFECYCLE", lifecycle_event_type=None),
    )
    assert any("Onboarding or Offboarding" in item for item in blockers)


def test_accepted_lifecycle_proposal_creates_four_control_items(populated_database):
    lifecycle_proposal = proposal(
        case_type="EMPLOYEE_LIFECYCLE",
        lifecycle_event_type="ONBOARDING",
        title="Onboarding control review — EMP-001",
        recommended_validation_tools=["lifecycle_control_check"],
    )
    request_id, generated = generate_proposal(
        populated_database,
        request_text="Onboard fictional EMP-001 on 2026-08-20.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(result=ProviderResult(proposal=lifecycle_proposal)),
    )

    case_id = review_proposal(
        populated_database,
        request_id=request_id,
        reviewer_id="OPS-002",
        decision="ACCEPTED",
        review_note="Verified the fictional employee, date, owner, and workflow type.",
        proposal=generated,
    )

    assert populated_database.execute(
        "SELECT event_type FROM lifecycle_events WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == "ONBOARDING"
    assert populated_database.execute(
        "SELECT COUNT(*) FROM lifecycle_items WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == 4


def test_reviewed_new_employee_proposal_creates_person_and_onboarding(populated_database):
    new_hire_proposal = proposal(
        case_type="EMPLOYEE_LIFECYCLE",
        lifecycle_event_type="ONBOARDING",
        title="Onboarding control review — Jane Smith",
        subject_person_id=None,
        recommended_validation_tools=["lifecycle_control_check"],
    )
    request_id, generated = generate_proposal(
        populated_database,
        request_text="A new fictional employee is onboarding on 2026-08-20.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(result=ProviderResult(proposal=new_hire_proposal)),
    )

    case_id = review_proposal(
        populated_database,
        request_id=request_id,
        reviewer_id="OPS-002",
        decision="EDITED",
        review_note="Added the reviewed synthetic employee details and exact start date.",
        proposal=generated,
        new_employee_details={
            "full_name": "Jane Smith",
            "manager_id": "MGR-001",
            "team": "Operations",
            "location": "London",
        },
    )

    person = populated_database.execute(
        "SELECT person_id, is_fictional FROM people WHERE full_name = 'Jane Smith'"
    ).fetchone()
    assert tuple(person) == ("EMP-041", 1)
    assert populated_database.execute(
        "SELECT event_type FROM lifecycle_events WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == "ONBOARDING"
    assert populated_database.execute(
        "SELECT COUNT(*) FROM lifecycle_items WHERE case_id = ?", (case_id,)
    ).fetchone()[0] == 4


def test_human_acceptance_creates_only_an_open_case_and_is_audited(populated_database):
    request_id, generated = generate_proposal(
        populated_database,
        request_text="Review synthetic EMP-001.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(),
    )

    case_id = review_proposal(
        populated_database,
        request_id=request_id,
        reviewer_id="OPS-002",
        decision="ACCEPTED",
        review_note="Verified all fictional identifiers and the effective date.",
        proposal=generated,
    )

    case = populated_database.execute(
        "SELECT status, closed_at FROM cases WHERE case_id = ?", (case_id,)
    ).fetchone()
    assert tuple(case) == ("OPEN", None)
    review = populated_database.execute(
        "SELECT decision, applied_case_id FROM ai_reviews WHERE request_id = ?",
        (request_id,),
    ).fetchone()
    assert tuple(review) == ("ACCEPTED", case_id)
    assert populated_database.execute(
        "SELECT COUNT(*) FROM audit_events WHERE entity_type = 'AI_REVIEW' AND case_id = ?",
        (case_id,),
    ).fetchone()[0] == 1


def test_human_rejection_creates_no_case_and_duplicate_review_is_blocked(populated_database):
    initial_cases = populated_database.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    request_id, generated = generate_proposal(
        populated_database,
        request_text="Review synthetic EMP-001.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(),
    )
    assert review_proposal(
        populated_database,
        request_id=request_id,
        reviewer_id="OPS-002",
        decision="REJECTED",
        review_note="The request lacks sufficient fictional evidence.",
    ) is None
    assert populated_database.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == initial_cases
    with pytest.raises(ValidationError, match="already been reviewed"):
        review_proposal(
            populated_database,
            request_id=request_id,
            reviewer_id="OPS-002",
            decision="ACCEPTED",
            review_note="Second decision must not be accepted.",
            proposal=generated,
        )


def test_review_requires_note_and_complete_locally_validated_fields(populated_database):
    request_id, generated = generate_proposal(
        populated_database,
        request_text="Review synthetic EMP-001.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(),
    )
    with pytest.raises(ValidationError, match="review note"):
        review_proposal(
            populated_database,
            request_id=request_id,
            reviewer_id="OPS-002",
            decision="ACCEPTED",
            review_note=" ",
            proposal=generated,
        )
    with pytest.raises(ValidationError, match="Resolve these review items"):
        review_proposal(
            populated_database,
            request_id=request_id,
            reviewer_id="OPS-002",
            decision="EDITED",
            review_note="Still missing a subject.",
            proposal=proposal(subject_person_id=None),
        )


def test_activity_combines_ai_result_and_human_decision(populated_database):
    request_id, generated = generate_proposal(
        populated_database,
        request_text="Review synthetic EMP-001.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(),
    )
    review_proposal(
        populated_database,
        request_id=request_id,
        reviewer_id="OPS-002",
        decision="EDITED",
        review_note="Corrected the fictional title.",
        proposal=generated.model_copy(update={"title": "Edited fictional control review"}),
    )
    activity = list_ai_activity(populated_database)
    assert activity[0]["request_id"] == request_id
    assert activity[0]["status"] == "COMPLETED"
    assert activity[0]["decision"] == "EDITED"
    assert activity[0]["created_workflow"] == "General Operations"


def test_acceptance_rolls_back_case_if_review_audit_fails(populated_database, monkeypatch):
    request_id, generated = generate_proposal(
        populated_database,
        request_text="Review synthetic EMP-001.",
        requested_by="OPS-001",
        synthetic_confirmed=True,
        provider=FakeProvider(),
    )
    initial_cases = populated_database.execute("SELECT COUNT(*) FROM cases").fetchone()[0]

    def fail_review_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr("opsguard.ai_service.record_audit_event", fail_review_audit)
    with pytest.raises(RuntimeError, match="simulated audit failure"):
        review_proposal(
            populated_database,
            request_id=request_id,
            reviewer_id="OPS-002",
            decision="ACCEPTED",
            review_note="Verified fictional fields.",
            proposal=generated,
        )

    assert populated_database.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == initial_cases
    assert populated_database.execute("SELECT COUNT(*) FROM ai_reviews").fetchone()[0] == 0
