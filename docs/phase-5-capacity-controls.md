# Phase 5 — Secondary workforce compliance

All employee IDs, hours, rates, billing values, cases, and evidence are fictional.

This separate capacity and timecard workflow is not part of onboarding or offboarding. It
exists to demonstrate that PeopleOps Assurance Lab's primary employee-lifecycle case foundation can be
reused for a second operational control without creating a disconnected application.

## File contracts

Expected capacity requires:

- `employee_id`
- `reporting_period`
- `expected_hours`
- `fictional_hourly_rate`

Reported timecards require:

- `employee_id`
- `reporting_period`
- `reported_hours`

The reporting period is an ISO Monday. Hours must be finite values from 0 through 168.
The clearly labelled fictional rate must be finite, nonnegative, and no more than
10,000. Only CSV and non-macro XLSX files are accepted. Files are limited to 5 MB and
10,000 rows for this local demonstration.

Any invalid row blocks the entire import. Duplicate keys remain importable because they
are business findings. The database stores accepted rows, file metadata, and a SHA-256
fingerprint; it does not store the original file.

## Reconciliation priority

For each fictional employee ID and reporting period:

1. Duplicate expected
2. Duplicate reported
3. Missing timecard
4. Unmatched reported
5. Underreported
6. Overreported
7. Compliant

Duplicate keys are excluded from hours and fictional financial totals until corrected.
Every noncompliant result creates a `CAPACITY_COMPLIANCE` case through the generic case
service, plus one task and one exception. The run is atomic: if any case or control cannot
be created, the run and every record it attempted to create are rolled back together.
Capacity cases cannot be created manually or from an AI recommendation because every case
must remain traceable to accepted source batches and a reconciliation record.

## Formulas

- Difference in hours = reported hours − expected hours.
- Fictional billing at risk = max(expected − reported, 0) × fictional hourly rate.
- Fictional overbilling exposure = max(reported − expected, 0) × fictional hourly rate.
- Recovered hours = min(max(corrected − original reported, 0), original underreported
  hours).
- Compliance rate = compliant keys ÷ all reconciliation keys.
- Correction rate = discrepancies with at least one correction ÷ all discrepancies.

High findings are due in 2 calendar days, Medium in 3, and Low in 5. Missing, duplicate,
and unmatched records are High. Hour differences up to 4 are Low, more than 4 through 8
are Medium, and more than 8 are High.

## Human review and audit

Investigation notes and correction evidence record their author and UTC timestamp. Hours
differences and missing timecards require corrected hours that match expected hours;
duplicates require a canonical-hours confirmation; unmatched records require a documented
disposition. Confirming correction evidence completes the generated task and resolves the
generated exception in the same transaction. It does not close the case: final closure is a
separate, explicit human decision after the shared readiness check passes. Closed cases reject
late correction evidence.

Case, task, and exception ownership is limited to fictional Operations people. Managers may
act as reviewers, but are not offered as control owners. The shared Case workspace displays
the source batches, reconciliation result, correction history, and a direct handoff back to
the investigation screen.

Audited actions include synthetic file import, reconciliation, case/task/exception
creation, investigation notes, correction evidence, status changes, reassignments, and
resolution.

## Command center and investigation queue

The investigation screen begins with management metrics for compliance, open cases,
high-priority findings, overdue corrections, recovered hours and fictional financial
exposure. Written summaries accompany reconciliation, control-progress and hours charts.

The operational queue sorts open findings before closed findings, then considers overdue
status, severity and nearest deadline. Selecting a finding explains the classification,
shows expected and reported values, identifies its synthetic source batches, and presents a
seven-stage evidence timeline from accepted files through human closure. Direct actions open
the shared Case workspace or prefill a bounded agent investigation. The complete reconciliation
table and Excel evidence pack remain secondary evidence views.
