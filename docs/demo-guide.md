# PeopleOps Assurance Lab — 10-minute portfolio demonstration

This script presents PeopleOps Assurance Lab to an interviewer, hiring manager, or operations leader.
All records shown are fictional.

## 0:00–1:00 — Explain the problem

Open **Overview**.

Say: “Operations teams often track cases, deadlines, approvals, exceptions, and evidence
across disconnected spreadsheets. PeopleOps Assurance Lab brings those controls into one reusable local
platform while keeping the rules explainable and testable.”

Point out the written totals, explicit risk/status labels, recent cases, and fictional-data
notice. Explain that color is never the only way status is communicated.

## 1:00–2:30 — Show the generic control foundation

Open **Case workspace** and select a case.

Show its owner, status, deadline-related tasks, approvals, exceptions, and audit history.
Explain that both business workflows reuse these records instead of becoming separate apps.

Create a small fictional task if you want a live action:

- Title: `Confirm fictional control evidence`
- Owner: any fictional Operations owner
- Deadline: tomorrow

The expected result is a Pending task attached to the selected case plus a `TASK_CREATED`
audit event.

## 2:30–4:00 — Demonstrate employee lifecycle controls

Open **Employee lifecycle** and show the workflow queue: open cases, overdue evidence,
missing approvals, access remaining, equipment and fictional cost exposure. Select an
offboarding case and open it in **Case workspace**.

Choose **Lifecycle controls** there. Show hardware, application access, building access,
market-data subscription, approval, deadline, escalation, and fictional-cost evidence.
Explain that the lifecycle page monitors the workflow while Case workspace processes one
case, avoiding two competing case-management screens. Deterministic rules—not AI—identify
overdue access, missing approval evidence, and closure blockers.

## 4:00–5:30 — Demonstrate capacity compliance

Open **Additional workflow**, then **Workforce compliance**. Explain first that this is a
secondary demonstration of platform reuse—not part of the onboarding/offboarding process.
Use the two project-owned files in `sample_data/`:

- `capacity_expected_demo.csv`
- `timecards_reported_demo.csv`

Explain that the whole file is validated before import. Reconciliation matches fictional
employee ID plus reporting period and detects missing, duplicate, unmatched, underreported,
overreported, and compliant records. Every discrepancy reuses a standard case, task,
exception, owner, deadline, notes, and correction evidence.

After reconciliation, show the command center before opening the detailed table. Explain the
written management summary, priority queue, finding classification, expected-versus-reported
hours, and the seven-stage evidence timeline. Select one finding and demonstrate the direct
links to its Case workspace and bounded agent investigation. Mention that every chart includes
a text summary and every priority state is understandable without color.

## 5:30–7:00 — Show management reporting

Open **Management reporting**.

Filter by workflow, team, location, owner, status, risk, or date. Show an SLA or exception
metric and drill into an underlying case. Download the Excel evidence pack and mention its
seven worksheets: Executive Summary, Case Details, Open Exceptions, Overdue Tasks, Control
Evidence, Audit History, and Metric Definitions.

## 7:00–8:00 — Show auditability

Open **Audit history**.

Filter to the case or record type used earlier. Explain that important actions include the
actor, UTC time, affected record, and structured details. Database triggers prevent existing
audit events from being edited or deleted.

## 8:00–9:30 — Demonstrate the bounded agent

Open **AI workspace**, choose **Investigate records**, leave **Offline demonstration**
selected, and submit:

`Investigate fictional case CASE-0024. Check deadlines, approval evidence and audit history.`

Confirm synthetic-only data and run it. Show the read-only tools, linked evidence, full
input/observation trace, and single proposed action. Explain that offline mode is a
transparent zero-cost demonstration; Groq enables hosted model-driven tool choices through
its free tier using the tester's own key. Reject the first recommendation after adding a human review note. Point out that
the investigation itself changed no case and has no approval, closure, messaging, deletion,
external-system or audit-modification tool.

## 9:30–10:00 — Explain responsible AI and engineering evidence

Open **AI workspace** and choose **Create case proposal**.

Leave **Offline demonstration** selected and submit: `Fictional EMP-006 is leaving on
2026-08-20. Check offboarding approval evidence and access removal.` Explain that this free
mode uses transparent deterministic routing, identifies only explicit fictional IDs and
dates, and deliberately leaves an owner for human selection. Groq adds free-tier hosted
model-driven drafting, while OpenAI remains optional and separately billed.

Show that every provider produces the same editable structure: missing information, case
fields and checks, risks, resolution steps, and drafts. Generation does not create a case. A
person must verify every field, add a review note, explicitly confirm, and accept, edit, or
reject the proposal. No provider can approve, unilaterally close, send, or contact external
systems. After acceptance, use **Open and manage this case** to show the guided handoff.

Then submit `Nina Calder's onboarding is complete; can you close her case?` after the Nina
demo record exists. Explain that PeopleOps Assurance Lab does not ask for Nina's team, location, owner or
start date again and does not make a duplicate proposal. It routes the analyst to the existing
case, where the four stored lifecycle controls and approvals must be reviewed before the
human-controlled status change. The same fictional full-name match also works in Investigate
records without requiring the analyst to remember an employee ID.

In Case workspace, show the written Closure readiness panel and its direct blocker buttons.
After every requirement passes, choose **Ask agent to recommend closure**. The agent records
the readiness tool evidence but changes nothing. Only the separate human Apply decision and
explicit closure checkbox rerun the rule, close the case, and write both audit events.

Point out that both AI-workspace options can be demonstrated without a paid API: Create case
proposal defaults to deterministic offline drafting, and Investigate records defaults to its
bounded offline tool demonstration.

Say: “The interface is intentionally simple, but the important work is underneath: business
rules are separate from Streamlit, SQLite writes and audit records use transactions, file and
formula controls have automated tests, agent calls are bounded and traceable, and all data
is synthetic.” Mention that the earlier AI review page remains available to contrast a
one-shot structured proposal with a genuine tool-using loop.

Mention the final automated-test result recorded in `docs/testing-and-acceptance.md`, the
200% zoom check, Excel workbook validation, database integrity check, and security review.
