---
title: "Lighthouse System Architecture"
created_date: 2026-11-23
update_date: 2026-11-28
status: APPROVED
---

# Lighthouse System Architecture

Craig approved this system architecture and the initial development plan on
2026-11-23 under [Craig Architecture](standards/Craig-Architecture.md). This is an
approved design, not a claim of implemented behavior. The
[decision register](../decisions/open-questions.md) records adopted choices,
bounded delegation and remaining execution/evidence gates.

## Product boundary and first outcome

The target architecture automates authorized development handoffs between
independent agents using GitHub as the shared coordination record. Craig keeps
consequential decision and merge authority. Koios Cold remains the first real
configured project; its rules, repository, workspaces and verification commands
belong to its profile.

Craig approved an [assisted interim release](../development/interim-release.md)
on 2026-11-28. Its first demonstration follows an authorized Issue through Dot's
PR, exact-head Codex review, a revision on that PR, Craig's actual merge and the
next manual handoff. Craig relays the implementation/revision work to the
existing Dot. T02 and automatic Dot delivery/T08 are deferred; the original
automatic handoff goal remains unfinished. Synthetic-profile evidence retains
its offline isolation meaning. Notification delivery alone proves no worker claim.

Under the approved RQ-05 rollout policy, the earlier integration proofs use
controlled Lighthouse work and Dot-authored PRs. Koios is the first real configured
project and stays inactive until its private bindings are verified and Craig
approves activation. Concrete live targets require his separate approval.

## Technical baseline

Craig approved one local Python process, TOML project profiles, and a SQLite
internal workflow ledger on 2026-11-23 (RQ-02). GitHub remains authoritative for
repository facts. The deployment details below are adopted as the initial design.

Start with a headless process, explicit manual composition and a command-line
operator surface.
Use one authoritative ledger for this deployment; coordination across independent
ledger files or multiple hosts is outside the initial scope.
Use the existing Python 3.14 environment for feasibility work; establish the
supported runtime and pinned dependency set in T00. No source packages or
runtime configuration are created by this documentation.

SQLite supplies transactional local persistence; atomically committing a claim,
transition, audit entry, and pending dispatch is a design requirement, to be
tested in T05. SQLite does not make an external agent launch atomic with that
transaction. [SQLite transactional guarantees](https://www.sqlite.org/transactional.html).

## Responsibility ownership

| Area | Owns | Boundary |
| --- | --- | --- |
| Domain | Eligibility, dependencies, allowed transitions, role checks, review freshness, active-work invariants | Pure decisions over normalized facts and explicit time inputs; no SDK, SQL, HTTP, or TOML imports |
| Application | Reconciliation, transactional claims, dispatch sequencing, receipt processing, recovery and operator queries | Calls inward-owned contracts; makes no provider-specific eligibility rules |
| Adapters | GitHub translation, SQLite transactions, Codex sessions, Dot delivery and receipts, secret resolution | Implement narrow contracts and translate failures into application vocabulary |
| Composition and CLI | Load validated configuration, select adapters, wire dependencies, start/stop and show status | Outer entry points; imports do not launch services or open connections |

The full target architecture follows this shape; source dependencies point
inward. Its Dot adapter/worker delivery edge is deferred for the interim release:

```mermaid
flowchart LR
    GH[GitHub adapter] --> APP[Application coordinator]
    APP --> DOMAIN[Workflow rules]
    APP --> STORE[Ledger contract]
    STORE --> DB[SQLite adapter]
    APP --> AGENTS[Agent dispatch contracts]
    AGENTS --> CODEX[Dedicated local Codex sessions]
    AGENTS --> DOT[Dot adapter and cloud coordinator]
    DOT --> WORKER[Dot local implementation worker]
```

## Authoritative state

| Information | Authority | Lighthouse treatment |
| --- | --- | --- |
| Issue content, labels and their actors; PR author, base, head, reviews and merge | GitHub | Keep attributed observations and refresh decision-critical facts before action |
| Accepted work-order snapshot, project reservation, phase, dispatch IDs, receipts and transition history | SQLite ledger | Canonical internal execution state; never fabricate a GitHub approval or merge |
| Roles, repository identity, branches, paths, label mapping, verification requirements and limits | Validated project profile | Store a profile fingerprint with accepted work; changed authority or scope requires reconciliation |
| Logs, status displays and workflow labels/comments | Derived operational views | Rebuild or reconcile from the authorities above; a label is not proof of review or merge |

Provider observations are not a competing copy of repository truth. The ledger
records why Lighthouse acted on particular observed revisions. An agent's
completion receipt is execution evidence; GitHub must confirm its claimed PR or review.

## Workflow and admission

The approved RQ-03 admission policy requires an open Issue, a ready label applied
by the configured Lead or Craig, no blocked marker, complete dependencies, a captured scope and
verification contract, and a free project reservation. Never infer authorization
from arbitrary Issue text. Rank ready work deterministically using configured
priority labels, then creation time and Issue number.

For managed dependencies, completion means a verified merged run. An unmanaged
dependency needs an explicit Lead/Owner resolution before admission. Captured
scope changes require renewed authorization before another dispatch. The
[work intake contract](../development/work-intake.md) defines label names, Issue
fields, dependency evidence and PR linkage under Craig's delegation. The execution
phases below describe the full target workflow. The interim release uses the
manual operating boundary in [its scope contract](../development/interim-release.md);
the table grants no automatic implementation/revision dispatch.

| Phase | Entry evidence | Next permitted action |
| --- | --- | --- |
| Ready candidate | Admission facts above | Atomically reserve the project and create an implementation dispatch |
| Implementation queued | Durable work order and dispatch ID | Send the same ID through Dot's adapter |
| Implementing | Attributed acceptance and external run identity | Observe the existing run and its PR; retain reservation |
| Review queued | Linked, non-draft PR by the configured implementer, in the expected repository and integration branch | Capture its current head and dispatch Codex |
| Reviewing | Lead session receipt for that head | Observe GitHub's attributed review outcome |
| Revision queued | Latest relevant Lead review requests changes | Dispatch Dot against the same Issue and PR |
| Awaiting owner merge | Current head has valid Lead approval and required verification evidence | Notify Craig once and continue observing; there is no merge operation |
| Completed | GitHub confirms the expected PR was actually merged by Craig, review/verification evidence covers the merged head, and old executions are quiescent | Record completion and release the project reservation |

An approval applies only to its reviewed commit. A new head supersedes an older
approval and review request. Coalesce head updates while an older review stops;
do not launch overlapping reviews for obsolete heads. A comment-only review,
stale/dismissed approval, or another actor's approval cannot satisfy the Lead gate.
Record the reviewed PR head separately from GitHub's resulting merge commit;
these hashes need not match. Completion requires review evidence for the PR head
that was merged, submitted before the merge occurred. A populated test-merge SHA
does not establish that a PR merged. [PR merge metadata](https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request).

Closing a PR without merge, closing an Issue alone, or observing a merge by an
unexpected actor requires attention. Hold the reservation pending reconciliation.
Do not release it merely because a lease or timeout expired.

## Duplicate handling and failure recovery

1. Give normalized observations stable provider/revision keys. Repeated or
   reordered observations cannot create another transition or active work item.
2. In one explicit ledger transaction, check expected versions, reserve the
   project, record the transition and audit evidence, and enqueue a stable
   dispatch ID. Enforce one active work item per project with a database constraint.
3. Send external work after commit. Submission returns an acceptance/status handle;
   long agent work cannot block reconciliation or the other adapter endpoints.
   Persist acceptance, external run identity and outcome separately. Receiver
   claims must recognize the same dispatch ID.
4. Retry transport delivery only where the receiver can recognize that ID.
   Reconcile a lost acknowledgement through the existing run identity or claim.
   If acceptance cannot be established, hold the work and request intervention.
5. On restart, reconcile incomplete dispatches and fresh GitHub state before
   admitting work. Competing coordinator processes using that ledger must not
   obtain two claims.

Exactly-once external effects require receiver support. The integration proofs
must establish duplicate handling or demonstrate a safe attention hold. Neither
an HTTP success response nor an expired lease proves that an agent did or did not run.

Failures retain their work identity, cause, last confirmed state, and next owner.
Retryable network errors have bounded backoff. Permission failures, ambiguous
launches, changed scope, corrupted state, and approval requests become visible
attention states. A worker becoming unavailable never silently abandons its task.

## GitHub observation and identity

Use a configurable 60-second reconciliation interval, conditional requests,
serialized API calls, complete pagination, and rate-limit-aware backoff. Refresh
active PR heads and review/merge facts before consequential decisions. Startup
and periodic complete reconciliation supplement overlapping incremental scans.
Persist a cache body with its validator before relying on an unchanged response;
an incomplete page or failed request cannot become an empty authoritative result.

GitHub recommends webhooks, with efficient conditional polling when webhooks are
unavailable. Local polling avoids adding public ingress for the first deployment.
[GitHub REST practices](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api).
The activity feed is an optional hint, with limitations recorded in the
[integration assessment](integration-assessment.md).

| Action | Identity and credential boundary |
| --- | --- |
| Poll repository state | Read-only, repository-scoped Codex App token |
| Publish derived workflow metadata | Narrow Codex App writer; it cannot grant readiness, submit reviews, or merge through its application contract |
| Implement, push and create/update a PR | Dot App in Dot's own context and checkout |
| Review and submit findings | Codex App in the dedicated Lead review context; distinct from the implementer |
| Merge and release | Craig outside the engine; no owner credentials or merge/tag capability in orchestration ports |

Use configured numeric actor identities, validated against provider data. Each
adapter receives only its required credentials; do not hand Dot's key to Codex
review sessions or route ordinary runtime work through Craig's personal login.
The existing broad App registrations are not an excuse for broad runtime tokens.

GitHub's current basic protections do not themselves enforce the named Lead
reviewer or Craig-only merging. Lighthouse must detect violations and hold work;
this design does not claim a security boundary against an administrator or an
independently misused App credential.

## Project profiles and candidate layout

A participating repository may own portable project policy at the fixed
`.lighthouse/project.toml` path. A separately approved definition commit/digest
and local machine bindings resolve into the existing validated profile; the
repository supplies neither paths nor credential references or activation
authority. See the [split configuration contract](../development/configuration.md).

Separate shared service settings from per-project TOML profiles. A profile
identifies the source-control adapter and repository, integration/release
branches, Owner/Lead/implementer identities, separate workspace references,
credential references, label mapping, dependency/priority conventions, and
verification requirements. Store real paths and credential bindings locally.
Committed examples use synthetic values and cannot activate a live project.

Reject unsupported fields or policies explicitly. The first implementation
supports one active work item per project and mandatory independent review and
human merge. A profile cannot turn those safeguards off. Adding another supported
project should require configuration and its instructions, without changing the core.

Candidate source homes, created only when a task needs them:

```text
src/lighthouse/
  domain/                 workflow facts, policies and transitions
  application/            coordination use cases and consuming contracts
  adapters/               github, sqlite, codex and dot implementations
  configuration/          TOML loading and boundary validation
  cli.py                  operator commands
  bootstrap.py            explicit composition
tests/                    domain, application, adapter and controlled integration checks
profiles/examples/        inactive synthetic project examples
config/examples/          inactive service examples
```

Keep contracts focused on actual consumers. Use cohesive modules and informative
docstrings; split by responsibility as the implementation earns boundaries. No
generic helper collection, container framework, broker, server database, Docker
deployment, or web frontend is included in the initial design.

## Operator experience and rollout

Start and stop a local foreground headless process explicitly. Provide profile
validation and read-only status showing project, Issue/PR, phase, head, active
dispatch, last observation, failure/approval hold, and next actor. JSON logs carry
correlation IDs and bounded summaries; the ledger owns transition history.
Credentials and callback secrets stay outside tracked files, audit payloads,
logs, fixtures and prompts. Store secret references rather than secret values.

Notify on meaningful transitions, approval needs, or failures; suppress unchanged
poll noise. Operator recovery must recheck authority and external state, without
commands that manufacture approvals, merges, or completion. Windows autostart,
additional concurrency and an optional dashboard are later decisions.

Craig approved the [initial plan's](../development/initial-plan.md) feasibility-first
stage in RQ-04. The 2026-11-25 recovery amendment, recorded in merged PR #16,
permits independent offline foundations while production adapters and
dispatch wait for acceptance of their respective capability evidence. The plan's
explicit parked PR #15 exception changes development sequencing only; it does not
add a runtime reservation-release transition or permit uncertain retries. One
implementation writer, independent review, Craig-only merges and separate live
activation approvals remain required. The 2026-11-28 interim amendment selects
manual Dot handoffs for assisted T09. Removing routine Owner relay, including
revisions and merge-gated next work, remains the deferred automatic outcome.
