# Phase 8 — bounded operations investigation agent

## What makes this an agent

The earlier AI review assistant makes one model call and returns a proposal. The Operations
Investigation Agent runs a controlled loop: it receives a goal, selects a tool, observes the
result, decides whether another tool is needed, and finishes with a structured conclusion.
That multi-step tool and observation loop is the agentic behavior.

PeopleOps Assurance Lab deliberately uses one bounded agent, not several. One trace is easier for an
operations analyst, auditor or hiring manager to understand, test and challenge.

## Available tools

| Tool | Evidence returned |
|---|---|
| `lookup_fictional_person` | Fictional identity, role, manager, team and location |
| `find_related_cases` | Cases connected to one fictional person |
| `inspect_case_record` | Case plus tasks, approvals, exceptions, lifecycle and capacity records |
| `check_deadlines` | Written On track, Due today and Overdue states |
| `check_approval_evidence` | Generic and lifecycle approval evidence |
| `check_capacity_records` | Reconciliation variance and fictional financial exposure |
| `read_case_audit_history` | Latest immutable evidence for one case |
| `check_case_closure_readiness` | Local eligibility result plus every closure blocker |
| `summarize_control_queue` | Open, high-risk, approval, overdue and exception totals |

The provider cannot submit SQL. PeopleOps Assurance Lab owns each fixed query and binds IDs and dates as
parameters.

## Provider choices

- **Offline demonstration** — no model, network or fee. Deterministic routing exercises the
  real tools, trace, conclusion and approval boundary and is labelled honestly.
- **Groq API** — recommended free-tier hosted AI choice. Add your own Groq key, then choose
  Groq API. The hosted model dynamically chooses tools through PeopleOps Assurance Lab's bounded loop.
- **OpenAI API** — optional and separately billed. It uses Responses API function tools and
  the same local execution and human-review controls.

Optional settings can be placed in `.streamlit/secrets.toml` or environment variables:

```toml
GROQ_API_KEY = "replace-with-your-groq-api-key"
OPSGUARD_GROQ_MODEL = "openai/gpt-oss-120b"
OPSGUARD_AGENT_OPENAI_MODEL = "gpt-5.6-luna"
```

## Safety and human authority

- Synthetic-only validation runs before any provider.
- Exactly nine read-only tools are allow-listed.
- Identical repeated calls reuse the first observation and remain visible as Cached.
- Ten calls is the hard maximum; failure stops safely and applies nothing.
- The conclusion must match a strict schema and recommends at most one write.
- The provider never receives a write callback.
- A human reads the trace, records a review note, confirms, and applies or rejects.
- Create case, Add task, Add exception and Add note remain limited proposed writes.
- Recommend closure is permitted only after the local readiness tool reports eligible. It
  remains inert until a human explicitly approves it, and eligibility is rechecked before
  the existing status service closes and audits the case.
- Approval decisions, unilateral closure, resolution, messaging, deletion, filesystem,
  shell, browser, external integrations and audit modification remain out of scope.

## Quick demonstration

1. Run the app and open **AI workspace**, then choose **Investigate records**.
2. Keep **Offline demonstration** selected.
3. Enter: `Investigate fictional CASE-0024. Check deadlines, approval evidence and audit history.`
4. Confirm synthetic-only data and run the investigation.
5. Read the finding, evidence and proposed action.
6. Expand Evidence trace and inspect every input and observation.
7. Choose Do not apply for the safest first demonstration, add a review note, confirm and
   record the decision.
8. Open Audit history and find the investigation events.

For a closure demonstration, first complete every task, approval, required lifecycle control
and critical exception on a synthetic case. Ask whether that case is ready to close, inspect
the closure-readiness tool result, and show that the status remains unchanged until the human
selects Apply, records a review note, and checks the explicit closure confirmation.

## Automated evaluation

Thirty case-specific synthetic scenarios (`CASE-0001` through `CASE-0030`) verify that the
offline loop produces evidence, stays within its tool limit and leaves operational record
counts unchanged. Focused tests cover unknown tools, caching, safe stop failure, input
privacy, persistent trace, rejection, single-action application, audit evidence and duplicate
human-review protection.

Model quality should be evaluated again whenever the Groq or OpenAI model changes. A
production version would add versioned golden answers, adversarial prompts, authentication,
role authorization, retention controls, monitoring and formal security review.
