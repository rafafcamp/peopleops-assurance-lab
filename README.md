# PeopleOps Assurance Lab

**Human-controlled lifecycle, workforce compliance, and AI-assisted operations**

PeopleOps Assurance Lab is an independent portfolio project centered on fictional employee onboarding and
offboarding controls. It demonstrates approvals, access and equipment evidence, SLA
monitoring, exceptions, auditability, stakeholder coordination and management reporting.
All people, cases, organizations and operational records are fictional.

![PeopleOps Assurance Lab operational overview](docs/screenshots/overview.jpg)

The current version provides a local Streamlit application, a SQLite database, 40
repeatable employee-lifecycle demonstration cases, reusable case management, management-ready
reporting and optional human-supervised AI. A secondary workforce capacity and timecard
workflow proves that the same control foundation can support another business process rather
than being hard-coded only for lifecycle cases.

## Portfolio highlights

| Capability | What it demonstrates |
|---|---|
| Generic cases, tasks, approvals and exceptions | Reusable operational workflow design |
| Employee onboarding and offboarding | SLA, access, equipment and approval controls |
| Secondary workforce-compliance workflow | Reuse of the platform for file validation, reconciliation and recovery tracking |
| Management dashboard and Excel evidence packs | Executive reporting and audit-ready output |
| Append-only audit history | Traceability and control evidence |
| Human-supervised AI review | Responsible structured AI with explicit approval boundaries |
| Bounded operations agent | Tool selection, evidence gathering, stop limits and human-approved action |
| Accessibility foundation | Keyboard use, written statuses, readable layout and 200% zoom support |

The release contains eight Streamlit pages, 20 related SQLite tables, one primary lifecycle
workflow, one secondary reuse demonstration, optional AI assistance and an automated
regression suite.

## Privacy and safety

- Use synthetic data only.
- Do not add secrets, API keys, or real employee information.
- Do not connect this project to corporate systems.
- The local database and Streamlit secrets file are excluded from Git.
- The core app and offline agent demonstration work without an AI key. Groq is the
  recommended free-tier hosted AI option; OpenAI API remains optional and separately billed.

## Run the application

Requirements: Python 3.11 or newer and Git. The app was developed on Ubuntu 26.04 LTS
with Python 3.14.4. Automated GitHub checks cover Linux, macOS, and Windows with Python
3.13.

Local verification is complete on Ubuntu. The macOS and Windows jobs begin on the first
GitHub push, so confirm that all three checks are green before calling the public release
fully cross-platform verified.

Clone the repository first:

```bash
git clone https://github.com/YOUR-USERNAME/peopleops-assurance-lab.git
cd peopleops-assurance-lab
```

On Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Streamlit will print a local address, normally `http://localhost:8501`. Open that
address in a browser. Stop the application with `Ctrl+C` in the terminal.

If PowerShell blocks virtual-environment activation, run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that window and retry.

## Run the tests

From the project folder, with the virtual environment active:

```bash
python -m pytest
```

The tests use temporary databases and do not change the demonstration database.

For the complete release and manual acceptance procedure, see
[Testing and acceptance](docs/testing-and-acceptance.md).

## Reset local demonstration data

The application creates `data/opsguard.db` on first run. The legacy internal filename is
kept for backward compatibility. To reset it, stop the
application, delete only that database file, and start the application again.

## Development approach

This is an AI-assisted learning and portfolio project. I defined the operational use cases,
evaluated product decisions, tested workflows, identified inconsistencies, and iteratively
refined the controls and user experience with substantial generative-AI implementation
assistance. The project is presented as evidence of operational analysis, responsible AI
orchestration, control design, testing, and product judgment—not as evidence that every line
was written manually or of prior professional software-engineering experience.

The internal Python package, database filename, and `OPSGUARD_*` environment setting names
are retained as compatibility identifiers from the project's original working title. The
public product name is PeopleOps Assurance Lab.

## Current scope

Completed: project foundation, database initialization, fictional sample data,
accessible multi-page interface, generic case creation and assignment, tasks, human
approvals, exceptions, status controls, permanent audit history, lifecycle control
items, SLA monitoring, escalation, and provisioning/subscription costs.

Not yet implemented: authentication, business-system integrations, cloud deployment,
email delivery, and autonomous control decisions. These omissions are intentional safety
boundaries, not unfinished agent behavior.

## Phase 2 controls

- Every new case starts in Open status.
- Tasks require an owner and deadline.
- Approval requests must name a fictional human approver.
- Only the assigned approver can approve or reject a request.
- Rejections require an explanation.
- Exceptions require severity, ownership, and a resolution deadline.
- Resolution requires a written explanation.
- A case cannot close while it has an open task, outstanding approval, incomplete required
  lifecycle control, missing lifecycle approval, or open critical exception.
- Important actions create audit events that cannot be edited or deleted.

## Shared case identification

- Every workflow deliberately uses the same immutable `CASE-####` numbering system.
- Mixed lists display a separate business label: **Employee lifecycle — Onboarding**,
  **Employee lifecycle — Offboarding**, or **Workforce compliance — [discrepancy]**.
- The workflow label appears in case selectors, case summaries, Overview, management
  drill-downs, Audit history, AI investigation evidence and both Excel reports.
- Audit records retain their original case ID while showing the workflow and stored case type.

## Phase 3 lifecycle workflow

- Use Employee lifecycle as the monitoring queue for onboarding and offboarding volume,
  overdue evidence, missing approvals, access remaining and outstanding equipment.
- Create a lifecycle case for an existing fictional employee, or register a new synthetic
  employee and onboarding case together, then process it in Case workspace.
- Every case receives hardware, application access, building access, and market-data
  control items.
- Onboarding access must receive approval from the employee's assigned fictional manager
  before operations can mark it complete.
- Items show On track, Due today, Overdue, or Complete SLA text.
- Deterministic controls create high-risk onboarding exceptions and critical overdue
  offboarding-access exceptions.
- Days overdue determine written escalation levels from owner attention to critical.
- Costs show configured one-time cost, monthly subscription exposure, and estimated
  avoidable post-termination charges.
- Case workspace is the single detailed view for lifecycle controls, generic tasks,
  approvals, exceptions, notes, owner, status and append-only history.
- Case workspace shows one written Closure readiness panel, direct navigation to each
  blocking area, and the same rule enforced by the final status service.

## Phase 4 management reporting

- Open Management reporting to filter by workflow, team, location, owner, case status,
  risk, effective date, and control as-of date.
- Review onboarding/offboarding volume, SLA compliance, open and overdue cases,
  high-risk exceptions, missing approvals, completion timing, post-termination access,
  equipment, and fictional costs.
- Use the metric drill-down to select an underlying case and open it in Case workspace.
- Download a filter-matched Excel evidence pack with seven professionally formatted
  worksheets and plain-language metric definitions.
- Charts have adjacent text summaries, and status is always stated in words rather than
  communicated by color alone.

## Phase 5 secondary workforce-compliance workflow

- Open **Additional workflow**, then **Workforce compliance**, and use the project-owned files
  in `sample_data/` for a safe guided demonstration.
- This workflow is intentionally secondary: it proves that lifecycle's reusable case, task,
  exception, deadline and audit foundation can support another operational control.
- Imports validate required columns, fictional employee IDs, ISO Monday periods, hours,
  rates, file type, file size, and row count before storing any rows.
- Reconciliation detects missing, duplicate, underreported, overreported, unmatched,
  and compliant records by fictional employee ID and reporting period.
- Every discrepancy creates a standard PeopleOps Assurance Lab case, owned task, open exception,
  severity, deadline, and audit history instead of using a disconnected workflow.
- Investigation notes, correction evidence, corrected hours, and recovered hours remain
  attached to the discrepancy case and reconciliation record.
- A management-ready command center summarizes compliance, open and overdue findings,
  correction progress, hours and fictional financial exposure. Its priority queue opens a
  complete discrepancy explanation, evidence timeline, Case workspace, or bounded AI review.
- An eight-sheet capacity Excel workbook explains every formula and clearly labels all
  financial estimates as fictional.

## Phase 6 human-supervised AI review

- Open **AI workspace**, then **Create case proposal**, to turn a free-text fictional request into a structured case
  proposal, missing-information list, recommended deterministic checks, risk explanation,
  resolution steps, escalation draft, and management summary.
- Choose **Offline demonstration** for deterministic drafting, the free-tier **Groq API**
  for hosted model-driven drafting, or the separately billed **OpenAI API**.
- Every mode returns the same strict proposal structure. Model-backed modes receive only the
  fictional request plus a fictional ID allow-list; OpenAI response storage is disabled.
- Local rules verify subject, owner, effective date, and validation-tool selections.
- Generating a proposal never creates or changes a case. A human must review every field,
  add a review note, confirm the action, and accept, edit, or reject the proposal.
- For a new synthetic hire, the reviewer can choose **New fictional employee** and supply
  the fictional name, manager, team, location and exact start date before acceptance.
- Requests that clearly ask to inspect, update or close an existing case are not converted
  into duplicate new-case proposals. PeopleOps Assurance Lab matches the fictional case or full person name
  and offers direct links to the existing Case workspace or the investigation agent.
- Acceptance creates one Open case through the existing services. An accepted Employee
  Lifecycle proposal creates its onboarding/offboarding event and four standard controls;
  the AI cannot approve access, unilaterally close a case, send a message, or contact an
  external system. A visible **Open and manage this case** handoff leads to its controls.
- AI requests and human decisions are saved in `ai_requests` and `ai_reviews` and are
  also recorded in the append-only audit history.

### Configure optional model providers

Offline demonstration works immediately and needs no account, key, network or model. For a
free-tier model-driven draft, create a Groq account and API key, copy
`.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, replace only the Groq-key
placeholder, and restart Streamlit. The real secrets file is ignored by Git. Each GitHub
tester must use their own key; never publish yours. Free-tier availability and limits are
controlled by Groq. OpenAI configuration remains optional in the same secrets file.

## Phase 8 bounded operations agent

- Open **AI workspace**, then **Investigate records**, and describe a synthetic investigation
  using a case ID such as `CASE-0024`, employee ID such as `EMP-024`, or an existing
  fictional person's complete name. Names are deterministically matched to fictional IDs
  before either the offline or hosted provider runs.
- The provider selects from nine allow-listed read-only tools for people, related cases,
  attached controls, deadlines, approvals, capacity records, audit evidence, the queue, and
  deterministic closure readiness.
- Every tool input and observation is stored. Repeated calls are visibly cached, and every
  run stops after at most 10 calls.
- Investigation never applies its one limited recommendation. A human must inspect the
  trace, add a review note, confirm the action and apply or reject it.
- When every stored closure requirement passes, the agent may recommend closure. The
  recommendation changes nothing by itself. Applying it requires separate explicit human
  confirmation, reruns the local readiness check, changes the status, and audits both steps.
- **Offline demonstration** is free and works immediately. It exercises the real control
  loop but is clearly labelled as deterministic rather than model-driven.
- **Groq API** is the recommended free-tier hosted AI mode. Each tester supplies their own
  `GROQ_API_KEY`; PeopleOps Assurance Lab never stores it in SQLite.
- **OpenAI API** remains optional and separately billed.

See [Phase 8 agent design and acceptance](docs/phase-8-agent.md).

## Portfolio resources

- [Guided 10-minute demonstration](docs/demo-guide.md)
- [Testing and acceptance evidence](docs/testing-and-acceptance.md)
- [Portfolio case study and interview guide](docs/portfolio-case-study.md)
- [Architecture and control flow](docs/architecture.md)
- [Security and privacy controls](docs/security-and-privacy.md)
- [Development progress by phase](docs/progress-log.md)
- [Phase 8 agent design and acceptance](docs/phase-8-agent.md)
- `docs/PeopleOps-Assurance-Lab-Portfolio-Presentation.pptx` — presentation-ready project overview

The lifecycle, capacity, and reporting images in the presentation were captured under the
original working title. They are retained as verified workflow evidence; the current app and
public materials use PeopleOps Assurance Lab.
