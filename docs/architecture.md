# Architecture

PeopleOps Assurance Lab uses one local application with four clear responsibilities:

1. Streamlit displays information and receives user input.
2. Service functions coordinate case, task, approval, and exception operations.
3. Rule and reporting modules calculate workflow controls and management metrics.
4. SQLite stores local records and their relationships.

Keeping business rules outside the visual interface will make them easier to test and
explain. The first version intentionally avoids APIs, microservices, containers, cloud
infrastructure, and external systems.

## Database records

- `people` stores fictional employees, managers, and operations owners.
- `people.team` and `people.location` provide fictional reporting dimensions.
- `cases` stores the basic identity, owner, dates, status, risk, and recorded closure time.
- `lifecycle_events` stores onboarding or offboarding demonstration attributes.
- `lifecycle_items` stores item-level approval, completion, deadline, and cost evidence.
- `tasks` stores owned work, deadlines, and recorded completion time.
- `approvals` stores requests and human decisions.
- `exceptions` stores control problems, severity, ownership, and resolution evidence.
- `audit_events` stores append-only action history.
- `import_batches` stores accepted file metadata and SHA-256 fingerprints, not the
  original uploaded files.
- `expected_capacity` and `reported_timecards` store validated synthetic rows.
- `reconciliation_runs` and `capacity_reconciliations` store deterministic record
  matching and discrepancy results.
- `case_notes` and `capacity_corrections` store investigation, discrepancy-specific
  resolution type, correction, and recovered-hours evidence.
- `ai_requests` stores synthetic request text, the model identifier, result status, and
  strict structured proposal; it never stores the API key.
- `ai_reviews` stores one human accept, edit, or reject decision and any resulting case ID.
- `agent_runs` stores the request, provider/model, bounded status, and strict conclusion.
- `agent_tool_calls` stores the ordered tool inputs, observations, and execution status.
- `agent_reviews` stores one human apply/reject decision and resulting record ID.

Imports and workflow-specific lifecycle records will be expanded in their approved phases.

## Transaction safety

Each important change and its audit event are written in one database transaction. A
transaction is an all-or-nothing operation: if either part fails, neither part is saved.
Database triggers reject attempts to update or delete an existing audit event.

## Interface structure

- `app.py` initializes the application and top navigation.
- `app_pages/overview.py` presents operational totals and recent cases.
- `app_pages/case_workspace.py` is the universal detailed case view for shared controls,
  workflow-specific evidence, notes and audit history.
- `app_pages/employee_lifecycle.py` is the lifecycle monitoring queue, creation page and
  drill-through entry point; it does not duplicate detailed case processing.
- `app_pages/management_reporting.py` contains the filterable dashboard and Excel download.
- `app_pages/capacity_compliance.py` contains the secondary workforce-compliance reuse
  demonstration: upload, reconciliation, investigation and capacity reporting.
- `app_pages/ai_workspace.py` contains the synthetic request and human-review interface.
- `app_pages/operations_agent.py` contains investigation, evidence trace, and action review.
- `app_pages/audit_history.py` presents filterable read-only history.
- `opsguard/case_service.py` contains business behavior independent of Streamlit.
- `opsguard/audit_service.py` records and retrieves audit events.
- `opsguard/lifecycle_service.py` contains lifecycle setup, rules, SLA calculations,
  escalation, cost calculations and workflow-queue summaries independent of Streamlit.
- `opsguard/ui/lifecycle_case_panel.py` presents lifecycle-specific case evidence inside
  the universal Case workspace without moving business rules into the interface.
- `opsguard/ui/capacity_case_panel.py` presents linked source, reconciliation, and
  correction evidence inside the same universal Case workspace.
- `opsguard/reporting_service.py` creates the single filtered reporting dataset used by
  both the dashboard and export.
- `opsguard/excel_reporting.py` converts that dataset into a styled Excel evidence pack.
- `opsguard/import_service.py` validates synthetic CSV/XLSX files before atomic storage.
- `opsguard/capacity_service.py` contains matching, discrepancy, severity, deadline,
  correction, recovery, and capacity metrics independent of Streamlit.
- `opsguard/capacity_reporting.py` builds the capacity Excel evidence pack.
- `opsguard/ai_service.py` isolates offline, Groq and OpenAI draft adapters, the
  shared strict proposal schema, synthetic input gate, deterministic validations,
  persistence, and human-review transaction.
- `opsguard/agent_service.py` contains the provider-independent loop, nine read-only tools,
  provider adapters, call limits, trace, conclusion, and human-approved write boundary.

## Bounded agent control flow

1. A person confirms synthetic-only input and states an investigation goal.
2. The selected provider chooses from nine JSON-schema read-only tools.
3. PeopleOps Assurance Lab validates and records each call, executes a fixed parameterized query, and
   returns the observation. Identical repeated calls use a visible cached result.
4. The loop stops at 10 calls or when the provider returns a strict conclusion.
5. The conclusion can recommend at most one limited case, task, exception, note, or
   human-approved closure action.
6. The recommendation changes nothing until a human reads the trace, adds a review note,
   confirms the exact action, and applies or rejects it.
7. Approved writes reuse existing services and create append-only audit evidence.
8. Approval decisions, unilateral closure, resolution, messaging, deletion, integrations,
   and audit changes are never exposed as agent tools.

## Human-supervised AI flow

1. A person confirms that a free-text request contains synthetic data only.
2. PeopleOps Assurance Lab rejects empty, oversized, or real-looking email input before any API call.
3. The OpenAI Responses API returns a strict case proposal without tools or external actions.
4. Generation saves the proposal and audit event but does not create or change a case.
5. PeopleOps Assurance Lab checks the proposed subject and operations owner against fictional local IDs.
6. A human edits every field as needed and records an accept, edit, or reject decision.
7. Acceptance and its review record commit together and create only an ordinary Open case.
8. Approval, messaging, and final control decisions remain outside the AI service; closure
   can only be recommended and requires a separate human-approved service action.

## Capacity control flow

1. A fictional operations user uploads expected capacity and reported timecards.
2. The whole file is validated; any invalid row blocks the import.
3. Accepted rows are reconciled by fictional employee ID and weekly reporting period.
4. The deterministic priority identifies duplicates, missing/unmatched records,
   underreporting, overreporting, or compliance.
5. Every discrepancy creates a generic case, task, exception, owner, severity, and
   deadline through the existing Phase 2 services.
6. A discrepancy-specific correction confirmation atomically records evidence, completes
   its generated task, and resolves its generated exception.
7. The shared closure rule requires linked reconciliation evidence and a confirmed
   correction; final closure remains a separate human decision.
8. Metrics and Excel reports read the stored reconciliation and generic control records.

## Lifecycle control flow

1. An operations owner creates an onboarding or offboarding case.
2. PeopleOps Assurance Lab creates four standard item-level controls.
3. The employee's assigned fictional manager records required access approvals.
4. An operations owner records provisioning, return, removal, or cancellation.
5. A deterministic control run compares evidence and deadlines with the selected date.
6. Exceptions are created, updated, escalated, or resolved without duplication.
7. Every important human or system action is appended to audit history.
