# Phase 3 employee lifecycle controls

All examples and records in this workflow are fictional.

## Interface responsibilities

- **Employee lifecycle** is the workflow queue and creation page. It shows aggregate
  attention measures, filterable case rows, overdue controls, missing approvals, access
  remaining, equipment outstanding and fictional cost exposure.
- **Case workspace** is the single case-processing page. Lifecycle cases gain a dedicated
  Lifecycle controls area alongside the shared status, owner, tasks, approvals, exceptions,
  notes and append-only history.
- Creating or selecting a lifecycle case drills directly into Case workspace. No lifecycle
  evidence or behavior was removed; duplicated case-processing UI was consolidated.
- The creation page can select an existing fictional employee or atomically create a new
  synthetic employee and onboarding workflow. New employees receive a generated fictional
  ID and `example.test` email; onboarding is the only valid initial event for them.
- Lifecycle evidence is displayed as four separate control cards rather than one item
  dropdown. Every card shows its own identity, status, approval, deadline, SLA and completion
  evidence, followed by forms bound to that item ID only.

## Standard items

Every lifecycle case contains:

| Item | Onboarding approval | Example cost |
|---|---:|---:|
| Standard laptop | Not required | $1,200 one time |
| Core operations application | Required | $45 monthly |
| Building access badge | Required | $20 one time |
| Market-data subscription | Required | $180 monthly |

For onboarding, `COMPLETE` means provisioned. For offboarding, it means returned,
removed, or cancelled.

## Deterministic rules

1. Application, building, and market-data access cannot be completed during onboarding
   until the employee's assigned fictional manager approves it.
2. Only that assigned manager can record the decision.
3. Required pending items after their deadline create an SLA exception.
4. Late onboarding items are High severity.
5. Late offboarding application, building, or subscription removal is Critical.
6. A lifecycle case cannot close with open tasks, incomplete required items or approvals,
   or an open Critical exception.
7. Correcting the underlying item resolves its rule-generated exception at the next
   control run.
8. Running controls repeatedly updates existing findings instead of duplicating them.
9. Updating one lifecycle item changes only that item; sibling item statuses are preserved.

## SLA and escalation

- `ON_TRACK`: deadline is in the future.
- `DUE_TODAY`: deadline matches the selected control date.
- `OVERDUE`: required evidence is incomplete after the deadline.
- `COMPLETE`: evidence is complete or the item was already documented as not required
  in the original synthetic dataset.

Escalation is based on calendar days overdue:

- Level 1: 1–2 days, owner attention.
- Level 2: 3–5 days, manager escalation.
- Level 3: 6 or more days, critical escalation.

Business-day and holiday calendars remain postponed.

## Cost calculation

Configured costs are fictional examples. Potential avoidable cost applies to overdue
offboarding application and market-data subscriptions:

`monthly cost ÷ 30 × calendar days overdue`

This is a transparent operational estimate, not an accounting entry.

## Audit actions

- `FICTIONAL_EMPLOYEE_CREATED`
- `LIFECYCLE_WORKFLOW_CREATED`
- `LIFECYCLE_APPROVAL_DECIDED`
- `LIFECYCLE_ITEM_STATUS_CHANGED`
- `LIFECYCLE_CONTROLS_EVALUATED`
- `CONTROL_EXCEPTION_IDENTIFIED`
- `CONTROL_EXCEPTION_ESCALATED`
- `CONTROL_EXCEPTION_AUTO_RESOLVED`
- `CONTROL_EXCEPTION_REOPENED`
