# Phase 6 — Human-supervised AI controls

## Purpose

Create case proposal converts a fictional free-text operational request into a reviewable
structure. It creates new work only; Investigate records is the separate tool-using mode for
questions about existing cases. Neither mode is a decision maker.

## Provider choices

- **Offline demonstration** is the default. It uses transparent keyword and identifier
  rules to prepare a free draft without a language model or network connection.
- **Groq API** uses the recommended free-tier hosted model and requests the same strict JSON schema.
- **OpenAI API** uses the official Python library and Responses API structured output, with
  response storage disabled. It is optional and billed separately from ChatGPT.

All three modes feed the same `CaseProposal`, deterministic validation, saved-review and
human-approval path. Offline mode is deliberately labelled as deterministic rather than AI.
Set `OPSGUARD_GROQ_MODEL` or `OPSGUARD_AI_MODEL` to change the Groq or OpenAI model
without modifying application code.

Optional keys are read from `.streamlit/secrets.toml`, `GROQ_API_KEY`, or `OPENAI_API_KEY`.
They are not displayed, written to SQLite, included in audit details, or committed to Git.
The app remains fully usable when no key is configured.

## What the assistant can propose

- Structured generic case fields
- Missing information and explicit assumptions
- Deterministic validation checks to perform
- Detected operational risks
- Recommended resolution steps
- A draft escalation message that cannot be sent
- A draft management summary

## Enforced boundaries

- Synthetic data confirmation is mandatory before any provider runs.
- Non-`example.test` email addresses are rejected before transmission.
- Requests are limited to 5,000 characters.
- Draft providers have no tools and cannot write directly to SQLite.
- Structured output rejects unexpected fields and unsupported values.
- Subject and owner IDs must exist in the fictional local database.
- Owners proposed for a case must have the Operations role.
- Missing information blocks human acceptance until it is resolved or edited.
- A reviewer may create a new synthetic employee only for an Onboarding proposal and must
  supply the fictional name, assigned manager, team, location and exact effective date.
- A review note and explicit confirmation are mandatory.
- A proposal can be reviewed only once.
- Acceptance creates an Open case; it never approves access or closes work.
- Accepted Employee Lifecycle proposals also create the selected onboarding/offboarding
  event and all four standard control items through the lifecycle service.
- Rejection records the decision without creating a case.
- No message is sent and no external person or system is contacted.

## Audit history

`AI_PROPOSAL_GENERATED`, `AI_REQUEST_REFUSED`, or `AI_REQUEST_FAILED` records the safe
result status and model. `AI_PROPOSAL_REVIEWED` records the human decision, proposal ID,
and created case ID when applicable. Normal `CASE_CREATED` history is also recorded.
Credentials and raw provider errors are never included in audit details.

## Manual demonstration

1. Open AI workspace, choose Create case proposal, and leave Offline demonstration selected.
2. Select a fictional analyst.
3. Enter a request using IDs such as `EMP-006` and dates such as `2026-08-20`.
4. Confirm the synthetic-data statement and generate a free deterministic proposal.
5. Verify the fields, missing information, risks, checks, drafts, and assumptions.
6. Edit inaccurate or incomplete content and add a human review note.
7. Reject the proposal to prove no case is created, or accept it to create one Open case.
   For Employee Lifecycle, select Onboarding or Offboarding and verify four controls appear.
8. Open Case workspace and Audit history to inspect the resulting records.

Optionally repeat with Groq API or OpenAI API. Each mode must produce the same editable
proposal shape and must pass through the same human review before any case is created.

Never paste a real employee request, real email address, corporate secret, or production
record into this demonstration.
