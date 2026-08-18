# Testing and acceptance

## Automated release check

From the cloned `peopleops-assurance-lab` project folder:

```bash
python -m compileall -q app.py app_pages opsguard tests
python -m pytest -q
```

The suite covers database migrations, generic cases, audit immutability, lifecycle rules,
reporting formulas, Excel workbooks, import validation, capacity reconciliation, correction
formulas, AI structured output, agent tools and stop limits, human review boundaries,
configuration, and every page.

## Database checks

```bash
python -c "from opsguard.database import connect, initialize_database; initialize_database(); c=connect(); print(c.execute('PRAGMA integrity_check').fetchone()[0]); print(len(c.execute('PRAGMA foreign_key_check').fetchall())); c.close()"
```

Expected output:

```text
ok
0
```

`ok` means SQLite found no structural corruption. `0` means there are no broken
relationships between records.

## Manual acceptance checklist

Use fictional data only. Record Pass, Fail, or Not applicable beside every item.

### Application and navigation

- [ ] Start the app and confirm all eight pages appear.
- [ ] Refresh each page and confirm no error appears.
- [ ] Use only the keyboard to reach top navigation, filters, forms, buttons, and tables.
- [ ] Set browser zoom to 200% and confirm no page-level horizontal scrolling is required.
- [ ] Confirm focus is visible and every input has a meaningful label.
- [ ] Confirm status, risk, SLA, and validation results are written as text.

### Generic cases

- [ ] Create a fictional case with all required information.
- [ ] Confirm it starts in Open status and remains after browser refresh.
- [ ] View the case and assign a different fictional Operations owner.
- [ ] Move the case to In progress.
- [ ] Create a task with owner and deadline, then mark it Complete.
- [ ] Create a pending approval and record a decision as the assigned approver.
- [ ] Create an exception with severity, owner, and deadline, then resolve it with evidence.
- [ ] Try submitting missing or invalid information and confirm a clear correction message.
- [ ] Confirm the Closure readiness panel lists open tasks, approvals, required controls and
  critical exceptions in text, with direct buttons to the relevant case area.
- [ ] Try closing with each blocker type and confirm Closed is unavailable and the service
  independently rejects the status change.
- [ ] Resolve every blocker, confirm Closed becomes available, and confirm the explicit human
  closure checkbox is required.

### Employee lifecycle

- [ ] Create one fictional onboarding or offboarding case.
- [ ] Confirm creation opens that case in Case workspace.
- [ ] Confirm Employee lifecycle acts as a queue and does not duplicate case-processing forms.
- [ ] Filter the queue by event, status and Needs attention.
- [ ] Drill from the queue into the selected case in Case workspace.
- [ ] Confirm four lifecycle controls are created.
- [ ] Confirm Lifecycle controls appears only for an employee-lifecycle case.
- [ ] Confirm all four controls appear as separate cards without an item-selection dropdown.
- [ ] Update only one control and confirm the other three retain their previous statuses.
- [ ] Confirm required access cannot complete without the assigned manager’s approval.
- [ ] Run controls using a date that makes one item overdue.
- [ ] Confirm written SLA state, exception, severity, owner, deadline, and escalation.
- [ ] Confirm lifecycle closure is blocked until required evidence is complete.
- [ ] Add a note and inspect append-only history in Notes and history.

### Secondary workforce compliance

- [ ] Upload each project-owned sample CSV and confirm validation succeeds.
- [ ] Attempt an invalid file and confirm no partial rows are stored.
- [ ] Run reconciliation and verify all seven result types are represented.
- [ ] Open a discrepancy and confirm its case, task, exception, owner, and deadline.
- [ ] Add an investigation note and correction evidence.
- [ ] Confirm corrected and recovered hours use the documented formulas.

### Reporting and exports

- [ ] Apply workflow, team, location, owner, status, risk, and date filters.
- [ ] Confirm metrics and drill-down cases change consistently.
- [ ] Download the management workbook and confirm seven worksheets open correctly.
- [ ] Download the capacity workbook and confirm eight worksheets open correctly.
- [ ] Confirm all financial values and rates are labelled fictional.
- [ ] Confirm charts include adjacent written summaries.

### AI workspace — create case proposal

- [ ] Without a valid key, confirm Offline demonstration is selected and generation is enabled.
- [ ] Generate a draft containing `EMP-006` and an ISO date; confirm those explicit values
  are proposed while an unmentioned owner remains missing for human selection.
- [ ] Confirm an unknown ID such as `EMP-999` is not preselected.
- [ ] Add a test Groq key locally and confirm Groq API returns the same editable proposal shape.
- [ ] Select OpenAI API without a valid key and confirm only that provider is disabled.
- [ ] With a valid optional key, submit only a short synthetic request.
- [ ] Confirm a structured proposal appears and no case is created at generation time.
- [ ] Confirm unknown fictional IDs or missing required fields block acceptance.
- [ ] Reject one proposal and confirm no case is created.
- [ ] Accept or edit one proposal with a review note and explicit confirmation.
- [ ] Confirm the resulting case is Open—not approved or closed.
- [ ] Accept an Employee Lifecycle proposal and confirm its event plus four controls exist.
- [ ] For an onboarding proposal, choose New fictional employee, enter Jane Smith with
  synthetic organizational fields, and confirm the employee and workflow are both created.
- [ ] Ask to close Jane Smith's existing onboarding case by full name; confirm no new proposal
  is created and the page routes to the existing case or its investigation instead.
- [ ] Confirm stale internal fields such as `new_employee_team` are not shown for an existing
  fictional person whose team and location are already stored.
- [ ] Confirm no message is sent and no external system is contacted.

### AI workspace — investigate records

- [ ] In Offline demonstration mode, investigate `CASE-0024` with synthetic confirmation.
- [ ] Repeat using the existing fictional person's complete name instead of an ID; confirm the
  trace resolves the name to the correct fictional person and related case.
- [ ] Confirm a structured conclusion and ordered evidence trace appear.
- [ ] Confirm the trace contains only allow-listed read-only tools.
- [ ] Refresh, reopen the saved investigation, and confirm its trace persists.
- [ ] Reject one recommendation and confirm no operational record changes.
- [ ] Apply a second recommendation only after reviewing evidence, adding a note, and
  checking the explicit confirmation.
- [ ] Confirm exactly one proposed record is created and audited with the human actor.
- [ ] Ask the agent to close a blocked case and confirm its local readiness tool produces
  No action plus the exact blockers.
- [ ] Ask about an eligible case and confirm Recommend case closure changes no status before
  human review; apply it with a note and explicit confirmation, then confirm the local rule is
  rerun and both the status change and agent-review decision are audited.
- [ ] Confirm the agent cannot approve, unilaterally close, resolve, send, delete or alter
  audit history.
- [ ] Confirm Groq API completes the same request using a Groq key and no OpenAI key.

### Audit and security

- [ ] Confirm case, task, approval, exception, lifecycle, capacity, AI request, and AI review
  actions appear in Audit history.
- [ ] Confirm existing audit records cannot be edited or deleted.
- [ ] Confirm `.streamlit/secrets.toml` and backups are ignored by Git.
- [ ] Confirm API keys are not displayed in the app, database, audit details, screenshots,
  exports, or test output.

## Phase 7 release evidence

Release checkpoint on 2026-08-12:

- Python compilation passed.
- 83 automated tests passed in 5.67 seconds in the final clean run.
- SQLite integrity returned `ok`; foreign-key checking returned zero errors.
- The local demonstration contains 17 application tables, 49 fictional cases, and 80
  append-only audit events.
- Streamlit page tests passed for all seven pages.
- Management and capacity workbook structure, formulas, reconciliation, and required
  worksheets passed their automated checks.
- The nine-slide portfolio presentation rendered successfully and passed the slide overflow
  checker after visual inspection and correction.
- Secrets files and filename backups are Git-ignored and use owner-only local permissions.
- Source, database, reports, screenshots, and tracked files contain no discovered API key.
- A live OpenAI request was attempted with synthetic input and correctly rejected because
  the local secrets file still contains the documented placeholder, not a valid API key.

The browser-based 640-pixel check completed successfully for the Phase 6 AI page and the
portfolio screenshots were captured from the live seven-page application. The final
all-page repeat was interrupted by the browser-control session timing out; automated page
tests and the earlier Phase 4–6 reduced-width reviews remain green. This limitation is
reported rather than hidden.

## Phase 8 checkpoint evidence

Checkpoint on 2026-08-13:

- Python compilation passed.
- 128 automated tests passed after the unified AI workspace interface review.
- The suite includes 30 synthetic agent evaluation scenarios plus focused safety tests.
- The original 83 Phase 1–7 tests still pass.
- Automated Streamlit testing opened the eighth page in free offline mode without errors.
- Investigation leaves cases, tasks, approvals, exceptions and notes unchanged until a
  separate human decision applies exactly one permitted action.
- Live Groq and OpenAI calls remain optional environment-dependent checks; both adapters
  use the same allow-list, trace, stop limit and human approval boundary.

## Lifecycle interface-consolidation checkpoint

- 131 automated tests passed after the independent lifecycle-control card improvement.
- Employee lifecycle page rendering, queue metrics and Case workspace lifecycle rendering passed.
- Lifecycle queue calculations were verified as read-only.
- SQLite integrity returned `ok` and foreign-key checking returned zero errors.
- Existing lifecycle data and controls were preserved; only their interface responsibility changed.

## Draft-provider parity checkpoint

Checkpoint on 2026-08-14:

- Python compilation passed.
- All 135 automated tests passed in 7.41 seconds.
- Offline drafting, unknown-ID handling, Groq strict structured parsing, optional OpenAI
  configuration, saved review history and the default no-key page state are covered.
- SQLite integrity returned `ok`; foreign-key checking returned zero errors.
- Existing case creation, review, audit, agent, lifecycle, capacity and reporting tests pass.
- Live Groq and OpenAI generation remain optional environment-dependent checks.

## Portfolio workflow-hierarchy checkpoint

Checkpoint on 2026-08-14:

- Employee lifecycle is visibly identified as the primary workflow in the application shell,
  Overview page, navigation, README and portfolio case study.
- Capacity and timecards remains fully functional under **Additional workflow → Workforce
  compliance** as a labelled secondary demonstration of platform reuse.
- All 135 automated tests passed in 7.56 seconds; compilation and database checks passed.
- No database schema, stored record, reconciliation formula or operational control changed.
