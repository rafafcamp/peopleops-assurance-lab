# Progress log

## Phase 0 — Planning and local environment

- Status: complete
- Confirmed Linux, Python 3.14.4, SQLite 3.46.1, and Git 2.53.0.
- Found that the system Python lacked `pip` and the standard virtual-environment component.
- Agreed on English, no login, initial calendar-day SLA assumptions, 40 fictional cases,
  and a local development folder as the project location.

## Phase 1 — Project foundation and synthetic data

- Status: complete
- Created an isolated Python environment without requiring administrator access.
- Installed and pinned Streamlit, pandas, pytest, and openpyxl.
- Created the Git repository, safe ignore rules, application shell, SQLite schema,
  deterministic fictional dataset, documentation, and automated tests.
- Configured the test runner to find the local application package reliably.
- Accessibility foundation includes high contrast, readable text, keyboard focus,
  written status labels, and text explanations.
- Verification result: 6 automated tests passed; the application started successfully,
  returned a healthy status, rendered without browser errors, and had no horizontal overflow.
- AI and external integrations remain excluded.

## Phase 2 — Generic case management and audit log

- Status: complete
- Added generic case creation, status changes, and owner reassignment.
- Added owned tasks with deadlines and progress statuses.
- Added requests that only their assigned fictional manager can approve or reject.
- Added owned exceptions with severity, deadlines, and mandatory resolution evidence.
- Added an append-only audit history protected from update and deletion.
- Added Overview, Case workspace, and Audit history pages with accessible labels.
- Migrated the existing Phase 1 database without losing or duplicating cases.
- Verification result: 16 automated tests passed before final documentation review;
  all pages rendered without browser errors or horizontal overflow.
- Workflow-specific lifecycle rules, AI, and deployment remain excluded.

## Phase 3 — Employee lifecycle control workflow

- Status: complete
- Added a dedicated Employee lifecycle page without overloading generic case management.
- Added four item-level controls to every onboarding and offboarding case.
- Added assigned-manager approval gates and operations-only completion updates.
- Added written SLA states, deterministic exceptions, three escalation levels, and
  automatic resolution when underlying evidence passes.
- Added one-time, monthly, and potential avoidable post-termination cost calculations.
- Added closure protection for incomplete lifecycle evidence and critical exceptions.
- Preserved the user's existing Phase 2 case while migrating the local database.
- Accessibility verification passed at normal width and a 640-pixel viewport representing
  the reduced usable width of 200% zoom, with no page-level horizontal overflow.
- Verification result: 31 automated tests passed and all inspected pages rendered without
  browser errors.
- AI, deployment, capacity compliance, and Excel reporting remain excluded.

## Phase 4 — Dashboards, reporting, and accessibility

- Status: complete.
- Added a management dashboard with workflow, team, location, owner, status, risk,
  effective-date, and control-date filters.
- Added onboarding/offboarding volume, open and overdue cases, SLA compliance,
  high-risk exceptions, missing approvals, average completion time with evidence
  coverage, access remaining, outstanding equipment, and fictional cost metrics.
- Added written chart summaries, metric definitions, and case-level drill-down into the
  existing Case workspace.
- Added a seven-sheet professional Excel evidence pack driven by the same filtered data
  as the dashboard.
- Added idempotent reporting migrations for fictional team/location dimensions and
  reliable case/task completion timestamps. Historical closure times were not invented.
- Added automated coverage for migrations, filters, formulas, drill-downs, timestamps,
  costs, workbook structure, and dashboard/export reconciliation.
- Increased accessible control sizing and line spacing while preserving written status
  labels, keyboard focus, responsive metrics, and 200% zoom support.
- Checkpoint result: 40 automated tests passed; compilation, SQLite integrity,
  foreign-key, repeatable-migration, workbook reconciliation/rendering, normal-width,
  keyboard-focus, and five-page 640-pixel accessibility checks passed with no console
  errors or page-level horizontal overflow.
- AI, external integrations, authentication, cloud deployment, email, and Phase 5 remain
  excluded from this checkpoint.

## Phase 5 — Capacity and timecard compliance

- Status: complete.
- Added synthetic CSV/XLSX import validation with file, schema, employee, Monday-period,
  hours, rate, size, row-count, and explicit synthetic-data controls.
- Added deterministic reconciliation by fictional employee ID and reporting period for
  missing, duplicate, underreported, overreported, unmatched, and compliant records.
- Added tested difference-in-hours, fictional billing-at-risk, fictional overbilling,
  severity, deadline, correction-rate, and recovered-hours formulas.
- Reused generic cases, tasks, exceptions, owners, statuses, deadlines, and append-only
  audit history for every discrepancy.
- Added investigation notes and human-reviewed correction evidence without automatic
  case closure.
- Added capacity metrics, text chart summaries, drill-through to Case workspace, and an
  eight-sheet professional Excel report.
- Added project-owned synthetic sample files that exercise every reconciliation result.
- Loaded one repeatable demonstration run into the local database: 7 keys, 1 compliant,
  and 6 discrepancy cases.
- Combined checkpoint result: 61 automated tests passed; compilation, repeatable
  migration, SQLite integrity, foreign keys, both workbook structures/formulas/renders,
  both workflows, investigation/correction drill-through, and six-page 640-pixel
  accessibility checks passed with no console errors or page-level horizontal overflow.
- The local demonstration database preserves all earlier records and now contains 48
  cases: the previous 42 plus 6 synthetic capacity discrepancy cases.
- AI, authentication, email, external integrations, cloud deployment, and real financial
  processing remain intentionally excluded.

## Phase 6 — Human-supervised AI review assistant

- Status: complete.
- Selected the official OpenAI Responses API with strict structured output and a
  cost-conscious default model that can be overridden through local configuration.
- Added free-text interpretation, structured case proposals, missing-information checks,
  deterministic validation-tool selection, risk explanations, resolution steps,
  escalation drafts, and management summaries.
- Added synthetic-data confirmation, real-looking email rejection, input-size limits,
  fictional ID allow-lists, strict output validation, safe API error messages, and no
  remote response storage request.
- Added mandatory human review, editable proposal fields, review notes, explicit
  confirmation, accept/edit/reject decisions, and single-review enforcement.
- Kept the AI unable to approve, close, send, contact, or directly modify case records.
  Accepted proposals create only a standard Open case through the existing service.
- Added `ai_requests` and `ai_reviews` plus append-only request/review audit events; API
  credentials and raw provider errors are never persisted.
- Added an optional local secrets template. The entire application and AI page continue
  to run safely without an API key.
- Verification result: 75 automated tests passed; compilation, repeatable migration,
  SQLite integrity, foreign keys, every application page, no-key behavior, 640-pixel
  accessibility width, and browser console checks all passed.

## Phase 7 — Testing, documentation, and portfolio presentation

- Status: complete, with one local AI-credential configuration item noted below.
- Reworked the README into an evaluator-friendly project entry point with a verified
  application screenshot, capability-to-skill mapping, and portfolio resource links.
- Added a 10-minute demonstration script, complete manual acceptance checklist, portfolio
  case study, interview talking points, security/privacy review, and production limitations.
- Added a nine-slide PowerPoint presentation built from verified application screenshots,
  database counts, and control evidence. Every slide includes source notes; the deck passed
  render, visual, and overflow checks after two layout corrections.
- Hardened secrets handling: Streamlit secret backups are now ignored, local secret files
  use owner-only permissions, common placeholders are treated as unconfigured, and
  configuration behavior is independently tested.
- Removed an environment-dependent UI test so the same suite passes with or without a local
  API key or secrets file.
- Final result: Python compilation passed; 83 automated tests passed in 5.67 seconds;
  SQLite integrity returned `ok`; foreign-key checking returned zero errors; all seven pages,
  both Excel evidence packs, migrations, controls, formulas, AI boundaries, portfolio files,
  and documentation links are covered.
- Verified local data at the checkpoint: 17 application tables, 49 fictional cases, and 80
  append-only audit events.
- A short live synthetic AI request was attempted. OpenAI rejected the documented placeholder
  key, confirming that a valid API key is not yet installed in `.streamlit/secrets.toml`.
  Mocked integration, structured output, error handling, and human-review tests pass; live
  generation remains the only unverified optional path.
- Portfolio scope is finished. Authentication, production database/deployment, external
  integrations, email, and autonomous control decisions remain intentionally postponed.

## Phase 8 — Bounded operations investigation agent

- Status: complete.
- Added a provider-independent tool loop that selects evidence, observes results, and
  chooses its next read-only step instead of producing only a one-shot proposal.
- Added eight tools for fictional people, related cases, case controls, deadlines,
  approvals, capacity records, audit evidence, and the control queue.
- Added complete traces, exact-call caching, a strict 10-call stop, structured conclusions,
  missing-evidence reporting, and at most one limited proposed write.
- Investigation cannot change operational records. Only a confirmed human decision can
  create a case, task, exception or note through existing services.
- Added free offline demonstration, a model-driven provider adapter, and optional OpenAI mode.
- Added `agent_runs`, `agent_tool_calls`, and `agent_reviews` plus append-only audit events.
- Added 30 synthetic evaluation scenarios and focused boundary tests.
- Consolidated agent investigation and one-shot case drafting under one **AI workspace**
  navigation menu, with clear **Investigate records** and **Draft new case** choices.
- Replaced raw recommendation JSON with readable business labels, a plain-language effect,
  and editable action fields. The original proposal and human-approved version remain separate.
- Verification result: Python compilation passed and all 128 automated tests passed.

## Interface consolidation — lifecycle queue and universal case workspace

- Status: complete.
- Reframed Employee lifecycle as the workflow queue and creation area, with open-case,
  overdue, missing-approval, post-termination access, equipment and fictional-cost evidence.
- Moved lifecycle item processing, assigned-manager approvals, deterministic control runs,
  findings and costs into a Lifecycle controls area inside Case workspace.
- Added Notes and history to Case workspace for all workflows, making it the single detailed
  location for ownership, status, tasks, approvals, exceptions, notes and audit evidence.
- Added direct drill-through after lifecycle selection and creation, including protection
  from stale case-status filters.
- Replaced the lifecycle item-selection dropdown with four persistent control cards. Each
  card shows its own evidence and contains forms tied directly to its unique item ID.
- Added regression coverage proving that updating one control preserves all three siblings.
- Verification result: Python compilation passed, all 131 automated tests passed, SQLite
  integrity returned `ok`, and foreign-key checking returned zero errors.

## Draft-provider parity

- Status: complete.
- Added the same three visible provider choices to **Draft new case** as the investigation
  page: Offline demonstration, a free model-driven option, and optional OpenAI API.
- Added a transparent deterministic draft provider that works without an API key, network
  connection, or language model and preselects only fictional IDs and ISO dates explicitly
  present in the request.
- Added a provider adapter that requests and validates the same strict `CaseProposal`
  schema used by hosted drafting.
- Preserved the synthetic-data gate, saved proposal history, deterministic validation,
  editable human review, one-review limit, Open-case-only acceptance, and append-only audit.
- Added regression tests for offline routing, unknown IDs, structured provider output and the
  default no-key interface.
- Verification result: Python compilation passed, all 135 automated tests passed in 7.41
  seconds, SQLite integrity returned `ok`, and foreign-key checking returned zero errors.

## Portfolio workflow hierarchy

- Status: complete.
- Positioned Employee lifecycle as the primary product workflow in the application tagline,
  navigation order, Overview page, README and portfolio case study.
- Moved capacity and timecards under **Additional workflow → Workforce compliance** and
  labelled it as a secondary proof that the control foundation is reusable.
- Preserved all reconciliation, discrepancy-case, correction, reporting and audit behavior;
  no database records or business rules were removed or merged unnaturally into lifecycle.
- Verification result: all 135 automated tests passed in 7.56 seconds; Python compilation,
  SQLite integrity and foreign-key checks passed.

## Fictional new-hire and lifecycle proposal completion

- Status: complete.
- Added a reviewed Employee lifecycle path that creates a new synthetic employee and their
  onboarding case with four standard controls in one atomic transaction.
- Restricted this path to fictional first/last names, known synthetic teams, locations and
  managers; duplicate names are blocked and generated emails use `example.test`.
- Renamed Draft new case to **Create case proposal** and linked it visibly to the separate
  **Investigate records** mode so creation and investigation have distinct purposes.
- Added an explicit lifecycle event field to the proposal schema. Accepted lifecycle
  proposals now use the lifecycle service and receive the complete four-control workflow.
- Added a human-reviewed New fictional employee choice to onboarding proposals so the
  employee, case, lifecycle event, controls and AI review commit as one transaction.
- Added regression tests for creation, duplicate prevention, rollback, lifecycle validation,
  accepted proposal controls and the new interface state.
- Verification result: Python compilation passed and all 143 automated tests passed in
  8.10 seconds; SQLite integrity and foreign-key checks passed.

## Cross-workflow case identification

- Status: complete.
- Preserved the shared `CASE-####` identifier while adding consistent business labels for
  lifecycle onboarding, lifecycle offboarding and each workforce-compliance discrepancy.
- Added workflow labels to mixed case selectors, summaries, Overview, lifecycle and capacity
  tables, management drill-downs, Audit history and agent read-only evidence.
- Added workflow and case-type context to management Excel sheets and workflow context to
  the capacity-compliance workbook.
- Future `CASE_CREATED` audit details now include the stored case type; historical events are
  labelled at read time through their unchanged linked case records.
- No database migration or historical-record rewrite was required.
- Verification result: Python compilation passed and all 146 automated tests passed in
  7.54 seconds; SQLite integrity and foreign-key checks passed.

## Free-tier hosted Groq provider

- Status: complete.
- Replaced the visible local-model provider with Groq in both Create case proposal and
  Investigate records, preserving Offline demonstration and optional OpenAI modes.
- Added a shared dependency-free Groq HTTPS client, strict Pydantic JSON schemas for case
  proposals and agent conclusions, OpenAI-compatible tool calls, and safe provider errors.
- Groq keys are loaded only from local Streamlit secrets or the environment and are never
  displayed, committed, audited or written to SQLite.
- At that checkpoint, kept the agent's eight read-only tools, trace, caching, ten-call stop, one-action proposal
  limit and separate human approval transaction unchanged.
- Removed obsolete local-model settings, tests and user instructions. Each GitHub tester
  must provide their own Groq key; free-tier limits and availability are provider-controlled.
- Verification result: Python compilation passed and all 151 automated tests passed in
  7.78 seconds; SQLite integrity, foreign-key and secret-exclusion checks passed.

## Groq live compatibility hardening

- Status: complete.
- Added an explicit PeopleOps Assurance Lab user-agent so Groq's Cloudflare boundary accepts requests from
  the dependency-free HTTPS client.
- Made optional tool dates required-nullable so Groq and OpenAI strict tool validation can
  represent “use today's date” without rejecting `null`.
- Separated Groq's read-only evidence-gathering prompt from its final structured conclusion,
  preventing the model from treating JSON as a nonexistent tool and reducing repeated tokens.
- Added one bounded retry using Groq's exact safe reset duration when the free-tier
  token-per-minute limit is reached. Provider response bodies and credentials remain hidden.
- Added regression coverage for the user-agent, safe HTTP error categories, nullable tool
  fields, exact retry timing and the split tool/conclusion instructions.
- Verification result: live authentication, chat completion and a complete three-tool
  synthetic investigation passed against `openai/gpt-oss-120b`; no real application records
  or proposed actions were changed during the live test.

## New-hire proposal and relative-date usability

- Status: complete.
- Added an explicit saved subject strategy so clear new-hire requests open directly in the
  **New fictional employee** review path instead of defaulting to an existing-person list.
- Explicit fictional name, team and location text is prefilled for human review; manager and
  owner identifiers are never invented and remain required selections when absent.
- Added provider-independent relative-date rules: explicit weekdays are preserved,
  onboarding/start week ranges use Monday, and offboarding/deadline week ranges use Friday.
- Standard missing-field reminders are recalculated from the current reviewed fields, so
  resolved `subject_person_id` and `effective_date` placeholders no longer need manual deletion.
- Historical unreviewed proposals are normalized from their saved request and original request
  date when reopened, without changing accepted records or database schema.
- Verification result: the exact Nina Calder Groq request produced the new-employee path,
  Operations team, São Paulo location and 2026-08-17 start date; all live-test writes were
  isolated to a temporary synthetic database.

## Existing-case AI routing and field consistency

- Status: complete.
- Added a provider-independent intent check before case drafting. Requests to inspect, update,
  complete, reassign, reopen, resolve or close an existing record no longer create a misleading
  duplicate proposal or consume a hosted-model request.
- Exact fictional case IDs and complete fictional person names route to the best matching open
  case, with lifecycle event preference when onboarding or offboarding is stated.
- Added a readable redirect panel to open the Case workspace or prefill an evidence-based agent
  investigation. Existing saved proposal AIR-0020 now routes to Nina Calder's CASE-0058 without
  rewriting or deleting its historical AI record.
- Expanded canonical missing-field cleanup to cover raw provider keys such as
  `new_employee_name`, `new_employee_team`, `new_employee_location` and `new_manager_id`.
- Added deterministic existing-person name reconciliation to both drafting and investigation,
  giving Offline demonstration, Groq and OpenAI the same fictional record identity.
- Case closure remains human-controlled and is blocked by the shared service rule until all
  tasks, approvals, required lifecycle items and critical exceptions are complete.
- Verification result: Python compilation passed and all 170 automated tests passed in
  7.93 seconds; the real database routed the reported request to CASE-0058, and SQLite integrity
  plus foreign-key checks passed.

## Guided case management and human-approved closure

- Status: complete.
- Added a shared deterministic Closure readiness calculation covering open tasks,
  outstanding generic approvals, incomplete required lifecycle controls, missing lifecycle
  approvals and open critical exceptions. The Case workspace and final status service use
  exactly the same result.
- Added written readiness metrics, a complete blocker list and direct buttons to Tasks,
  Approvals, Lifecycle controls and Exceptions. Closed is unavailable until the rule passes,
  and direct closure also requires an explicit human confirmation.
- Added **Open and manage this case** after direct or AI-reviewed case creation, preserving
  separate creation and processing screens while making the handoff obvious.
- Added the ninth read-only agent tool, `check_case_closure_readiness`, and the limited
  Recommend case closure action. The recommendation is inert until human application and the
  readiness rule is rerun at that moment.
- Hosted-model closure output is independently checked and automatically downgraded to No
  action when local eligibility fails. The offline provider follows the same rule.
- Approved closure records the ordinary `CASE_STATUS_CHANGED` event and a separate
  `AGENT_RECOMMENDATION_APPLIED` event with the human reviewer; no database migration was needed.
- Verification result: Python compilation passed and all 176 automated tests passed in
  8.97 seconds.

## Workforce compliance integrity and guided handoffs

- Status: complete.
- Made a reconciliation fully atomic across its run, discrepancy cases, tasks, exceptions,
  reconciliation records and audit evidence. A simulated control failure now leaves none of
  those records behind.
- Restricted generic case, task and exception ownership to fictional Operations people and
  approval assignment to fictional Managers. Reconciliation owners use the same policy.
- Added discrepancy-specific correction types for hours, duplicate and unmatched findings.
  Confirmation records evidence, completes generated tasks and resolves generated exceptions
  together, while final closure remains a separate human decision.
- Added workforce-specific closure blockers for missing reconciliation links, missing
  correction evidence and any unresolved discrepancy exception. Closed cases reject new
  correction evidence.
- Added reconciliation source and correction evidence to the universal Case workspace, plus
  direct, state-preserving handoffs between reconciliation, investigation and case management.
- Prevented manual or AI-created disconnected workforce-compliance cases and made both AI
  paths prefer capacity cases when capacity/timecard language is explicit. Agent evidence now
  includes correction records.
- Repaired six legacy fictional capacity cases from Manager to Operations ownership and wrote
  one append-only `CAPACITY_OWNERSHIP_REPAIRED` audit event per case.
- Verification result: Python compilation passed and all 180 automated tests passed in
  15.42 seconds; the live fictional database has zero workforce-compliance cases owned by a
  non-Operations person.

## Workforce compliance command center

- Status: complete.
- Replaced the table-first investigation screen with management KPIs, a written operational
  summary, reconciliation mix, correction progress and expected-versus-reported hours.
- Added an accessible priority queue ordered by open state, deadline, severity and nearest due
  date, with written states and actions that do not depend on color.
- Added a discrepancy evidence panel explaining the deterministic classification, synthetic
  source batches, hours, fictional financial context, owner, deadline and next human action.
- Added a seven-stage text evidence timeline covering accepted files, reconciliation, case
  creation, investigation, correction, control completion and final human closure.
- Added direct handoffs to the selected Case workspace and bounded agent investigation while
  keeping the full reconciliation table and Excel workbook as secondary evidence views.
- Added guided file-intake status and clear continuation between upload and reconciliation.
- Verification result: Python compilation passed, all 180 automated tests passed in 9.03
  seconds, and Upload, Reconciliation and Command center views rendered without exceptions.
  SQLite integrity passed with zero foreign-key violations and zero disconnected workforce
  compliance cases.
