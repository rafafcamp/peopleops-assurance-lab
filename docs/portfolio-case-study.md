# PeopleOps Assurance Lab portfolio case study

## One-sentence summary

PeopleOps Assurance Lab is a synthetic employee-lifecycle control platform that turns onboarding and
offboarding activity into owned evidence, approvals, deadlines, exceptions, audit history,
management reporting and human-reviewed AI recommendations.

## The business problem

Operational controls are often split across spreadsheets, inboxes, ticket notes, and manual
follow-ups. That makes it difficult to see missing approvals, overdue access removal,
unreturned equipment, timecard discrepancies, ownership, and evidence in one place.

## The solution

PeopleOps Assurance Lab centers on one primary workflow:

1. Employee onboarding and offboarding controls.

Expected-capacity and reported-timecard compliance is retained as a deliberately secondary
demonstration. It proves that the underlying cases, tasks, exceptions, owners, deadlines,
notes and append-only audit history can support another operational control without creating
a disconnected application. Management dashboards and Excel evidence packs read the same
stored records and formulas used by operational processing.

## Important design decisions

- **Deterministic rules remain authoritative.** Required fields, reconciliation, severity,
  deadlines, costs, closure gates, and formulas are ordinary Python functions with tests.
- **The interface does not contain business rules.** Streamlit receives input and presents
  results; service modules make decisions. This keeps behavior easier to test and explain.
- **Important writes include audit evidence.** Transactions keep the operational change and
  its audit event together so one cannot succeed without the other.
- **The second workflow reuses the platform.** Capacity discrepancies become normal cases
  rather than records in a disconnected second application.
- **AI is advisory.** Structured output, local validation, explicit human confirmation, and
  audit history keep final control decisions with a person.
- **Agent tools are bounded.** The agent can select read-only evidence tools, but a hard
  stop, full trace and separate human decision prevent autonomous control changes.
- **Synthetic data is enforced.** The project avoids real employee and corporate records and
  labels all rates and financial estimates fictional.

## Technical scope

- Python and Streamlit interface
- SQLite relational database with 20 application tables
- pandas validation and reporting data preparation
- openpyxl professional Excel exports
- pytest automated regression suite
- Free offline agent demonstration, free-tier Groq support, and optional OpenAI Responses API

## What this project demonstrates

- Translating operational requirements into explicit business rules
- Designing reusable cases and controls across different workflows
- Reconciliation logic and formula testing
- SLA, exception, escalation, ownership, and correction tracking
- Audit-ready evidence and management reporting
- Accessibility and clear error handling
- Responsible AI boundaries and safe secret handling
- Agent tool design, evidence tracing, stop conditions and evaluation scenarios
- Incremental delivery with documented checkpoints and regression testing

## Honest limitations

- It is a local single-user portfolio application with no authentication or permissions.
- It is not connected to HR, identity, billing, email, or corporate systems.
- SQLite is appropriate for this demonstration, not a large multi-user production service.
- Model-driven AI needs a tester-supplied Groq or OpenAI API key; the offline agent
  demonstration and all deterministic workflows remain free.
- Accessibility checks cover keyboard behavior and reduced viewport width but are not a
  substitute for a formal audit with assistive-technology users.

## Suggested interview explanation

“PeopleOps Assurance Lab's main purpose is controlling employee onboarding and offboarding: approvals,
access, equipment, deadlines, exceptions and evidence. I built those controls on a generic
case foundation, then added timecard reconciliation as a secondary workflow to prove that
the foundation was reusable. I kept calculations outside the interface and tested the
important rules. The agent investigates through read-only tools and cannot change a control
until a person reviews its trace and confirms one limited action.”

## Good follow-up topics

- How a critical unresolved exception blocks closure
- How duplicate and unmatched timecards are prioritized
- Why uploaded source files are validated atomically and not retained
- How dashboard metrics reconcile to Excel exports
- Why audit records are append-only
- How the AI generation and human review records are separated
- Why the agent has nine read-only tools, a 10-call stop and at most one proposed action
- What would change for production authentication, PostgreSQL, role permissions, and CI/CD
