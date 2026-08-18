# Phase 2 generic controls

This document describes deterministic controls already implemented and tested. A
deterministic control always produces the same result from the same input; it does not
use AI or guesswork.

## Cases

- Required: type, title, fictional subject, risk, owner, and effective date.
- New cases begin in `OPEN` status.
- Supported statuses are `OPEN`, `IN_PROGRESS`, and `CLOSED`.
- A case with an open task, outstanding approval or critical exception cannot be closed.
- Status and ownership changes are audited.

## Tasks

- Every task requires a title, fictional owner, and deadline.
- Supported statuses are `PENDING`, `IN_PROGRESS`, and `COMPLETE`.
- Creation and status changes are audited.

## Human approvals

- Every request requires a clear summary and assigned fictional manager.
- Only the assigned manager can decide the request.
- A decision can be recorded only once.
- Rejection requires an explanation.
- Requests and decisions are audited.

## Exceptions

- Every exception requires a category, description, severity, owner, and deadline.
- Supported severities are `LOW`, `MEDIUM`, `HIGH`, and `CRITICAL`.
- Resolution requires a written explanation.
- Creation and resolution are audited.

## Audit history

- Important actions are appended with actor, timestamp, record, and structured details.
- Existing events cannot be updated or deleted.
- Existing Phase 1 synthetic cases receive one traceable seed event.
