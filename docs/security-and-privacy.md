# Security and privacy controls

PeopleOps Assurance Lab is a local portfolio demonstration, not a production security product.

## Data boundaries

- Only synthetic people, cases, files, and operational evidence are permitted.
- Example email addresses use the reserved `example.test` domain.
- Financial rates and impacts are explicitly fictional.
- Original uploaded capacity/timecard files are validated but not retained.
- No HR, identity, billing, messaging, or corporate system is connected.

## Secrets

- The API key belongs only in `.streamlit/secrets.toml` or the process environment.
- `.streamlit/secrets.toml` and filename backups are ignored by Git.
- The example secrets file contains a placeholder and is safe to commit.
- PeopleOps Assurance Lab treats common placeholder values as unconfigured credentials.
- Local secret files use owner-only file permissions in the completed workstation check.
- API keys are not stored in SQLite, audit details, reports, screenshots, or source code.

## Application controls

- SQLite foreign-key checking protects record relationships.
- Parameterized SQL is used for user-controlled values.
- Important operational writes and audit evidence are transactional.
- Database triggers prevent existing audit events from being updated or deleted.
- File type, schema, size, row count, values, fictional IDs, periods, and formulas are
  validated before an import is stored.
- Human approvals, exception evidence, and closure gates are deterministic.

## AI controls

- The AI receives synthetic request text and a fictional local ID allow-list.
- Non-`example.test` email addresses and common key placeholders are rejected locally.
- Structured output rejects unknown fields and unsupported values.
- The model receives no tools and cannot write to SQLite directly.
- Generation does not create a case.
- A human must edit or verify the proposal, add a review note, and explicitly confirm.
- Accepted proposals create only an ordinary Open case.
- The AI cannot approve access, unilaterally close a case, send messages, or contact
  external systems. It may only propose closure after a local eligibility check; a separate
  explicit human decision reruns the rule and applies the status change.
- API failures are converted into safe messages without exposing raw credentials.
- Offline case drafting uses no network or model; Groq and OpenAI send only the confirmed
  synthetic request and bounded fictional context to the selected hosted provider.
- All draft providers return the same strict schema and have no direct database-write tool.

The Phase 8 agent adds these execution controls:

- Only nine allow-listed read-only tools are available during investigation.
- The model cannot submit SQL; fixed statements use parameter binding.
- Tool calls, inputs, observations, cached repeats, provider, model and human decision are
  recorded locally.
- Runs stop after at most 10 calls and failures apply nothing.
- A strict conclusion permits at most one proposed case, task, exception or note.
- The model never receives a database-writing callback; applying an action requires a
  separate human review note and explicit confirmation.
- Offline demonstration uses no model or network; Groq free-tier and OpenAI inference are
  optional hosted choices that require the tester's own secret key.
- The agent has no approval, closure, resolution, deletion, email, browser, filesystem,
  shell, external-integration or audit-modification tool.

## Production features intentionally postponed

Authentication, role-based authorization, encrypted centralized secret management, HTTPS,
deployment hardening, network controls, centralized monitoring, backups, retention policy,
security scanning, and formal accessibility/privacy review would be required before any
production use.
