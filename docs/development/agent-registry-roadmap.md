# Agent Registry Repository Investigation and Roadmap

Status: Pass 1 merged through [PR 70](https://github.com/craigholland/lighthouse/pull/70).
Its independent security review and documented acceptance gaps remain outstanding.
Pass 2 is independently reviewed and merged through
[PR 72](https://github.com/craigholland/lighthouse/pull/72), at
`dfa83675b26e55c3177b4ef3c4b164f1782395f6`.
Pass 3 ([Issue #73](https://github.com/craigholland/lighthouse/issues/73)) is
independently approved at `60deb39c14f7ef734ffdc0b7330f9c10bbf3c872` and merged
through [PR #74](https://github.com/craigholland/lighthouse/pull/74) at
`e5688cd7941134833ac6102fa8d2d4ab15c07ac4`. Its
[verification](agent-registry-pass3-verification.md) includes 339 passing backend
tests with nine external OpenBao skips, 35 native tests and actual Windows/Linux
Runtime wire evidence. Production enrollment and actual Agent integration were
not established; Pass 1 operational acceptance gaps remain.
Pass 4 has a consolidated [investigation](agent-registry-pass4-investigation.md),
[technical design](agent-registry-pass4-design.md) and
[gated handoff](agent-registry-pass4-handoff.md). Craig accepted a separate App
Server context as the first Codex target. Craig has now approved all nine decisions
(D1–D5, autonomous Connector,
A1/B1/C1). Specification v2.5 preserves immutable v2.3/v2.4 traceability.
No architecture decision remains open; explicit implementation release is pending.
Creating or merging the design PR does not release the Issue.
Production operations, Pass 4 implementation and Pass 5 remain unauthorized.

Original investigation: 2026-12-01. Status updated: 2026-12-02.
Lead Engineer: Codex. Implementation Engineer: Dot.

## Baseline and scope

This roadmap implements the Owner's Agent Registry and Identity Architecture
[Specification v2.5](../architecture/agent-registry-identity.md) through five passes.
It incorporates Craig's approved trusted-local-agent amendment to Section 2.5 and
preserves the current Windows workflow without separate accounts/logon sessions.
It preserves the current PostgreSQL,
OpenBao, Caddy, FastAPI and native desktop foundation. It introduces neither the
Communication Core nor automatic work dispatch.

The original pre-implementation investigation's `development` head was
`9e69ea208e9db821aa05ff8169b46c3781f8eb77`, verified against GitHub. Its source tree
is `4841a8886decb8c6f2dcb1f048d77498beac4e4b`. The investigation used an existing
checkout with that exact tree and subsequently created the local planning branch
`codex/agent-registry-roadmap` at the development head. Older review checkouts and
the locally stale development checkout were not used as implementation authority.

The original Owner-supplied v2.2 specification has SHA256
`38690F9686A3F7275B989F5A6D4522BE46F04A72472E01B2288EA46D5EBF3688`.
The repository's historical v2.3 records Craig's trusted-local-agent amendment;
active v2.5 includes all nine approved Pass 4 decisions and links unchanged v2.3/v2.4.
Provide the current versioned specification with the final approved handoff. The original
uploaded v2.2 remains unchanged. The bounded Pass 1 assignment and its technical
preflight are recorded in the [handoff record](agent-registry-pass1-preflight.md).

The governing repository sources are [AGENTS.md](../../AGENTS.md),
[Craig Architecture](../architecture/standards/README.md),
[Lighthouse bindings](../architecture/lighthouse-bindings.md), and the
[backend](../../src/backend/__ai__.md), [frontend](../../src/frontend/__ai__.md),
[Docker](../../docker/__ai__.md) and [development](./__ai__.md) local contracts.
The active repository no longer has a root `__ai__.md`; its current AGENTS.md
points to those local contracts. `_archive/` was not consulted.

## Existing functionality to reuse

| Existing owner | Reusable behavior | Required extension |
| --- | --- | --- |
| [Agent](../../src/backend/domain/agent.py), [ProjectRole](../../src/backend/domain/project_role.py), [permissions](../../src/backend/domain/permissions/message.py) | Native frozen/slotted identities, immutable permission collections and three canonical Message permission definitions. | Add domain-owned lifecycle to Agent; introduce the missing registry concepts. ProjectRole currently has no persistence or management service. Preserve identity semantics and existing permission values. |
| [ProjectService](../../src/backend/services/project_service.py), [RepoAccountService](../../src/backend/services/repo_account_service.py) | Native/Pydantic translation, application UUID creation and explicit CRUD transactions. | Add authenticated administrative use-case composition and audit participation without duplicating canonical CRUD or provider checks. |
| [Project registration](../../src/backend/services/project_registration.py), [account authorization](../../src/backend/services/account_authorization.py), [account registration](../../src/backend/services/repo_account_registration.py) | Short preliminary/final scopes, final binding revalidation, refresh claims and uncertain-commit reconciliation. | Carry attributable Owner authority through admission and final writes; audit local authority changes in their own transactions. Preserve the separation from external provider effects. |
| [TransactionManager](../../src/backend/services/contracts/transaction.py), [SessionTransactions](../../src/backend/infrastructure/database/sqlalchemy/transaction.py) | Nested scopes join; caught inner failures force rollback; uncertain commit is explicit; connections close before external I/O. | Compose audit and new repositories into the same Session. Add use-case-specific serialization and fresh database time, without a generic Unit of Work. |
| [Database and RepositoryScope](../../src/backend/infrastructure/database/sqlalchemy/session.py), [engine](../../src/backend/infrastructure/database/sqlalchemy/engine.py) | Lazy engine, disabled autobegin, worker affinity, bounded waits, PG17 and exact Alembic-head preflight. | Extend explicit wiring to registry/security repositories. Retain one process/worker and finite lock/query waits. |
| [GitHub request boundary](../../src/backend/services/api/github_api.py), [API composition](../../src/backend/services/api/project_api.py) | Host, Origin, CSRF, bounded bodies, sanitized errors, no-store and separated health probes. | Introduce independent Owner and Runtime authentication boundaries and restoration gating. The current browser guard is not Owner authentication. |
| [OpenBao adapter](../../src/backend/infrastructure/adapters/github/openbao_credentials.py), [CredentialStore](../../src/backend/services/contracts/credential_store.py) | Protected GitHub pairs, verified TLS, narrow AppRole, sealed-vault handling and guarded retention. | Keep this GitHub-specific contract intact. Owner authentication/recovery and Runtime signing need separate capabilities; no reuse of GitHub tokens, AppRole or Bao root as Owner/Runtime credentials. |
| [Caddyfile](../../docker/caddy/Caddyfile), [Compose](../../compose.yaml), [preflight](../../docker/caddy/check_deployment.py) | Client CA plus leaf admission, network isolation, restricted health routes and filtered logs. | Add a deliberately bounded Runtime ingress and authenticated Caddy-to-backend trust. Preserve native Owner administration and storage isolation. |
| [Workspace](../../src/frontend/src/components/Workspace.tsx), [App](../../src/frontend/src/App.tsx), [local transport](../../src/frontend/src/api/localSession.ts) | Navigation, explicit workflows, cancellation, focus handling and refusal to replay uncertain POSTs. | Add Owner authentication states, registry screens and distinct security transport. The existing CSRF cache must not become an Owner credential. |
| [PostgreSQL fixtures](../../tests/postgres_fixtures.py), [workflow tests](../../tests/test_postgres_workflows.py), [Linux runner](../../tests/verify_linux.py), [Caddy tests](../../tests/caddy/README.md) | Disposable databases, actual concurrency, failure injection, no-connection-during-I/O assertions, Windows/Linux and actual-proxy test boundaries. | Extend these facilities for security, registry and recovery; do not create a parallel test framework. |

## Conflicts and changes required in current code

These are changes from the accepted pre-Registry baseline to v2.3, rather than
evidence that the earlier infrastructure increment failed its own requirements.

1. **Owner authentication is absent.** `GithubRequestBoundary` accepts browser
   evidence and a process-wide CSRF token. `/api/github/configuration` supplies
   that token to admitted browsers. `localSession.ts` caches it in JavaScript.
   Neither establishes a human principal. Tauri currently registers only its
   scoped GitHub opener, with no authentication broker or signing commands.
2. **Administrative authority ends at the browser boundary today.** Existing
   services have no Owner authorization context or application audit repository.
   A new HTTP middleware alone would miss final authorization after provider/vault
   I/O. Registration, reconnect and refresh need attributable admission and current
   authority checks at consequential local changes, without holding a transaction
   across the external call. External effects must retain their honest limits.
3. **Registry identity is mostly new.** Agent and ProjectRole are domain-only.
   There are no AgentRuntime, Machine, RuntimeSession, RoleAssignment, enrollment,
   key, capability, Owner or application-audit tables/services. Agents UI is an
   explicit placeholder. A RepoAccount is a GitHub repository owner, not the
   Lighthouse human Owner; existing rows cannot be promoted into Owner identity.
4. **The present Caddy trust boundary is intentionally insufficient for Runtime
   identity.** It strips all caller headers, forwards health over plain HTTP, and
   exposes only two exact health GETs. Uvicorn has one HTTP listener and disables
   proxy-header trust. Runtime traffic needs a distinct approved route policy and
   authenticated upstream transport; setting a fingerprint header alone is unsafe.
   Co-located Runtimes should use the same authenticated Runtime ingress, without
   claiming Machine identity through the native Owner loopback endpoint.
5. **Restoration currently preserves data, not Registry authorization epochs.**
   The [restore runbook](openbao.md#coordinated-backup-and-restore) verifies DB/Bao
   references and metadata, but startup has no recovery-required gate. Introduce
   recovery control that cannot be cleared by restoring the same historical DB
   marker. Controlled restore must establish it before backend availability;
   uncertain restoration state stays blocked. Ordinary restart remains distinct.
6. **Migration and privilege assumptions must evolve.** Revisions
   `20261130_01` and `20261130_02` create/grant CRUD on exactly three application
   tables. Tests and restore instructions assert that inventory. Add new revisions
   and explicit grants; do not rewrite the deployed revisions. Application audit
   grants permit required append/read operations and deny ordinary UPDATE/DELETE/TRUNCATE.
   Other history/closure rules need use-case-specific enforcement and tests.
7. **Process-local recovery is not durable authentication idempotency.** Device
   attempts, locks and CSRF remain process-local. Reuse their bounded workflow
   patterns, but persist new enrollment, authentication and activation outcomes.
   A timer cannot establish Session validity or durable single use.
8. **Project relationships acquire deletion constraints in Pass 5.** Project CRUD
   currently permits internal hard deletion. New ProjectRole/assignment history
   must not cascade away with a Project. Enforce referential protection and a
   meaningful application failure where needed; no new deletion UI or soft-delete
   policy is included.

No conflict was found in the required Python 3.15+, native domain, UUID, PG17,
Alembic, explicit injection or transaction-ownership foundations.

## Security and integration prerequisites

Codex owns these technical recommendations and brings consequential choices to
Craig. They are concrete entry requirements for affected work, not extra passes.

| Decision | Finding and recommended direction | Must be settled before |
| --- | --- | --- |
| Owner authentication and trusted local Agents | Preserve Codex/Dot's current Windows account, desktop and authorized tools. Use independent Owner authentication and native credential custody to reduce accidental exposure; prove Owner-only API denial with Runtime credentials and absent Owner proof. Do not require separate accounts, logon sessions or OS containment of same-profile processes. | Trusted-local-agent policy is Owner-approved; authentication/custody implementation and native acceptance remain Pass 1 work. |
| Bootstrap and all-authenticators-lost recovery | Protected local procedure with separately held recovery material, permanent Owner UID, one-time/controlled authorization and fresh authenticator verification. Recommend high-entropy offline recovery material with one-way server verification; choose its reviewed construction and custody. No ordinary HTTP-only shortcut and no Bao root dependency. | Pass 1 schema and workflow completion. |
| Restoration control | Select a protected restore procedure/control record outside the rollback scope of the historical PG/Bao snapshots. Define how startup verifies current recovery state, interruption preserves it, and the protected recovery path works while ordinary administration is blocked. A DB-only boolean is insufficient as the sole evidence. | Pass 1 recovery implementation; extend in every later pass. |
| Machine identity transport | Prefer authenticated internal TLS with explicit proxy identity and current certificate mapping. Resolve how the TLS Runtime boundary coexists with the existing native loopback HTTP endpoint and one-worker launcher. No blanket forwarding-header trust, IP-based identity or generic remote administrative API. | Pass 3 schema/API transport contract and proxy implementation. |
| Runtime authentication and signing | Select an established proof-of-possession protocol/profile and maintained verification library compatible with Python 3.15. Define request/key/session binding, audience, nonce/replay rules, durable result recovery, lifetime and CNG-backed Windows signing. Pin required dependencies through existing locks; do not build custom cryptography or pretend the password-store API signs keys. | Pass 3 enrollment/authentication implementation. |
| First actual Agent integration | Recommend a dedicated Owner-selected Codex Runtime using a version-pinned App Server adapter. Observe a specific execution context and its real status, separately from Connector health. Determine attachment/ownership, transport, authentication, bounded observations and shutdown behavior before freezing Pass 3 contracts; formal acceptance is in Pass 4. Dot requires its own verified adapter and cannot be inferred from Codex success. | Adapter contract selection during preparation; live acceptance in Pass 4. |

Tauri's [capabilities documentation](https://v2.tauri.app/security/capabilities/)
describes WebView command access. Native custody reduces exposure but does not
contain unrestricted code with the Owner's local privileges. Windows evidence must
prove authentication, API authorization, hygiene and recovery in the current
trusted local workflow; it must not claim same-account hostile-process isolation.

### Codex integration evidence and limits

The installed executable reports `codex-cli 0.171.0-alpha.13.2`. Its read-only help
exposes `app-server`, stdio transport and protocol schema generation. Official
[App Server documentation](https://learn.chatgpt.com/docs/app-server) describes
JSON-RPC, thread status notifications and loaded-thread queries. A stored
`thread/read` does not load an execution context; its existence alone cannot prove
Agent availability. Prefer the documented local stdio surface for initial adapter
evaluation; the documentation labels TCP WebSocket transport experimental and
unsupported. The installed alpha build needs an explicit version/schema decision.

This establishes a concrete candidate integration surface. It does not establish
that an intended worker is authenticated, loaded or correctly attached. No App
Server, Agent turn, provider login or live Connector was started in this
investigation. The backend must not take ownership of model invocation or Agent
execution. The separately operated Runtime integration owns provider connectivity;
its provider credentials never enter the Lighthouse server.

## Pass dependencies and delivery

```mermaid
flowchart LR
    A[Pass 1 Owner authority audit and recovery] --> B[Pass 2 Registry identities]
    B --> C[Pass 3 Enrollment trust and Sessions]
    C --> D[Pass 4 Integration and presence]
    D --> E[Pass 5 Roles and integrated acceptance]
```

The foreign-key chain is Owner/audit/recovery foundation, then Agent and Machine,
then Runtime and Machine association, then key/enrollment/Session/activation,
then manifests/verification, then ProjectRole and RoleAssignment. Existing
Projects remain the ProjectRole parent. Exact table boundaries follow cohesive
domain responsibilities; every persistent record retains an independent UUID.

Plan one coherent feature branch and PR per pass, targeting `development`, with
internal commits for review. If a pass needs separate PRs for a meaningful
integration boundary, identify that split before assigning implementation. Five
passes do not require five giant commits or a separate Issue for every table.
Migrations form one reviewed Alembic chain, with no competing pass heads.

Each pass owns its UI, API, service, schema, audit, recovery and verification
changes. Later passes extend existing security/lifecycle owners. They do not
replace them with a second authority system. No empty services or production
stand-ins are needed for future concepts.

## Specification coverage

| v2.3 sections | Delivery ownership |
| --- | --- |
| 1-2 Owner authority and separation | Pass 1, preserved by every later pass. |
| 3-4 Identity relationships | Pass 2 core identities; Pass 3 Sessions and trust; Pass 4 Connector. |
| 5-8 Enrollment, cryptography, Machine trust and migration | Pass 3, using Passes 1-2 prerequisites. |
| 9-10 Capabilities and presence | Pass 4; foundational Session expiry/fencing are already enforced in Pass 3. |
| 11 and 17 RoleAssignment and consequential authorization | Pass 5, consuming current Session/parent authority from Pass 3. |
| 12 Lifecycle | Pass 2 native transitions; Pass 3 credential/Session effects; Pass 5 assignment effects. |
| 13-14 and 19 Audit and restoration | Pass 1 shared mechanism; each later pass adds its own state and failure cases. |
| 15-18 Architecture and persistence | All passes follow the current inward contracts, migration chain and UUID/transaction rules. |
| 20-21 and 23 Communication and scope limits | Establish the required identity contracts; messaging, work execution and autonomous coordination remain outside all five passes. |
| 22 and 24 UI and acceptance | Each feature's UI and tests ship in its owning pass; Pass 5 closes integrated acceptance. |
| 25-28 Planning, deferred choices and final model | This roadmap, the prerequisite decisions and the final Registry acceptance boundary. |

## Pass 1 Owner Authentication Audit and Recovery Foundation

**Depends on:** the accepted infrastructure baseline, approved trusted-local-agent
policy and selection of Owner authentication, custody, bootstrap and recovery
mechanisms above. The Agent adapter contract
investigation proceeds during this preparation; it does not require registry tables.

**Implementation boundary:** add native Owner/authenticator/Session/recovery and
audit values/errors under `domain/`; consuming contracts and focused services
under `services/`; infrastructure adapters, mappings and repositories under their
existing owners. Extend API composition and the Tauri native boundary, then add
Owner login/logout, recovery status and audit presentation. Scope native commands
narrowly; do not grant generic shell/filesystem access.

Protect existing GitHub configuration/attempt/status/candidate/poll/cancel/Save,
account check/reconnect, repository discovery and Project registration. Recommend
Owner-protected Workspace administration reads and credential diagnostics as well;
only explicitly classified safe health and narrowly defined authentication/recovery
surfaces are available before Owner authentication. Preserve read-only metadata
behavior, exact IDs, Origin/CSRF protections, no-store and refusal to replay POSTs.
The browser development preview must obey the same authentication requirements;
the native broker cannot be replaced by a developer-mode localhost bypass.

Carry attributable authority into current application workflows. Revalidate it
after external I/O before final local mutation. State changes and success audit
events share the same transaction; failed attempts use a separate bounded
persistence scope after rollback. An uncertain commit is reconciled, not reposted.
Establish persistent recovery gating before privileged route admission, including
restart during recovery and obsolete Owner-authenticator rejection.

**Migrations:** append Owner/authenticator/Session/recovery-control and audit
storage after `20261130_02`, plus explicit privileges. Do not rewrite or reset
Projects/accounts/bindings. An existing installation enters protected Owner
initialization with administrative operations blocked until bootstrap completes.
No Owner is inferred from GitHub login or machine username. Audit runtime grants
deny historical UPDATE/DELETE/TRUNCATE; normal startup performs no DDL.

**Acceptance:** actual PG proves singleton/bootstrap concurrency, authority plus
audit atomicity, audit failure rollback, independent failure recording, audit SQL
privileges, Session expiration/revocation and restoration of pre-revocation Owner
state. Actual Windows evidence proves user verification, native credential hygiene
and the unchanged same-account Codex/Dot workflow. API tests deny forged
Origin/CSRF-only, Runtime-like and Machine
credentials and reject an Owner revoked during external work before final write.
Existing GitHub/account/Project workflows remain usable by the authenticated Owner.
Recovery works with all authenticators lost, and without an ordinary Owner Session.

**Handoff:** Owner authentication, audit and restoration gate are usable shared
capabilities. No Agent or Machine participation is enabled by this pass.

## Pass 2 Core Identity and Registry

**Depends on:** Pass 1's authenticated administration, audit repository and
recovery gate. Preserve existing Agent/ProjectRole public imports when introducing
cohesive subpackages; relocation is justified only by actual responsibilities.

**Implementation boundary:** Agent lifecycle, AgentRuntime, Machine and historical
RuntimeMachineAssociation domain values; validated service inputs/outputs;
repositories/services and Owner-only API/UI management. Distinguish registration,
pending enrollment, active/suspended/retired lifecycle and later connection state.
Registration alone must not appear as authentication or availability.

Implement lifecycle transitions and current parent checks now; Pass 3 adds their
effects on Sessions/keys and Pass 5 adds effects on assignments. Do not create
placeholder Session or assignment implementations to simulate those future effects.
Suspension/reactivation preserves identity and history, and Agent reactivation
does not silently reactivate children. Machine retirement preserves Runtime identity.

**Migrations:** Agents, Machines, Runtimes and association history with native UUID
FKs, explicit lifecycle checks and one active Machine association per Runtime.
No automatic Machine enrollment from network observations or host names. Existing
PKI may later be explicitly mapped to new Machine identities; certificate metadata
and authenticated trust are completed in Pass 3.

**Acceptance:** PG FK/UUID round trips, concurrent association/registration,
historical retention and authorized lifecycle transitions; unauthorized UI/API
rejection; audit rollback with each state change; Owner registry management and
unchanged existing Workspace workflows. Restored registry state remains gated.

**Handoff:** Owner can manage persistent registry identities; enrollment, Runtime
authentication and connection/presence indicators remain unavailable.

## Pass 3 Enrollment Authentication and Machine Trust

**Depends on:** Pass 2 identities/association history and reviewed Runtime signing,
authentication, recovery and proxy transport contracts. As clarified by the Pass 3
Owner handoff, finalize provider-independent signing/transport contracts now;
production Codex/Dot adapter selection and implementation belong to Pass 4.

**Implementation boundary:** one-use enrollment, candidate/active/revoked public
keys, durable challenges/operations as required by the selected protocol,
RuntimeSession creation and replacement, authentication result recovery, minimum
lease expiry and fencing. Services use a single serialization policy, current
Agent/Runtime/Machine state and the specific originating key on each operation.
Permit authenticated unassigned Runtimes without granting ProjectRole authority.

Implement trusted Machine certificate mapping and authenticated upstream transport,
with separate Runtime and Owner route admission. Change Caddy's health-only route
and header policy only for the enumerated Runtime endpoints. Preserve health
behavior, storage isolation and the native Owner endpoint. Update Caddy preflight
allowlists for any narrowly required upstream TLS files; no DB/Bao/provider keys
are supplied to Caddy. Certificate revocation denies current application authority
even if an older TLS connection remains open or a proxy reload fails.

Key rotation and Machine migration use one prepare/activate operation. Preparation
grants no authority. Activation revalidates state, replaces key/association,
invalidates Sessions, advances fencing and writes audit atomically. Lost responses
query the durable operation. Lifecycle retirement/revocation now invalidates keys
and Sessions; no old key or Session regains authority on reactivation or restore.

**Migrations:** certificate metadata, key history, enrollment, authentication
operations and Sessions after their Agent/Runtime/Machine parents. Use stable
persisted predicates for uniqueness; expire prior active rows within the protected
transition before admitting replacements. Enforce one active Session, one-use
enrollment and authoritative key/association activation. Add finite replay/result
retention behavior through the selected protocol, without deleting required history.

**Acceptance:** real PG races for enrollment, Session creation/replacement,
idempotent lost-response recovery and migration/rotation rollback; no unsolicited
second Session; fresh time after lock waits; originating-key revocation; old fence
rejection. Actual proxy tests reject forged headers/direct-loopback Machine claims,
wrong/expired/revoked certificates and unauthenticated upstream callers. Actual
Windows signing proves protected key use; test logs contain no private material.
Recovery tests reject obsolete keys, Sessions and enrollment before reconciliation
and after completion. Any concrete live client/certificate target is confirmed
separately before execution.

**Handoff:** authenticated, expiring and fenced Runtime Sessions work end to end.
Pass 4 consumes this implementation rather than redefining Session authority.

## Pass 4 Runtime Integration Operations and Presence

**Current status:** all nine decisions approved; final design and Dot handoff
prepared. Only Craig's final review and explicit Issue release remain.
Implementation/G1/G2/G3 gates closed.
The [technical design](agent-registry-pass4-design.md) identifies the renewable
lease/original-receipt split, Session-lifetime verifier, bounded pulse proof storage,
protected client journal, exact local Codex observation, capability/evidence policy
and versioned recovery extension. See its D1–D5 decisions and the
[acceptance matrix](agent-registry-pass4-handoff.md#4-acceptance-matrix). Actual
Agent execution/provisioning requires a separate concrete approval even after
implementation release. The Pass 5 boundary below is unchanged.

The approved design uses dedicated bounded heartbeat issuance/attempt
budgets with a **100-concurrent-Runtime target, including a shared Machine
certificate**, while reserving unchanged Pass 3 control-operation limits. It
records the formal v2.4 amendment separating observed operation (Busy means
observed execution) from Owner-only Normal/Draining ParticipationMode. No
WorkAssignment or occupancy change follows. Capability claims explicitly distinguish
integration support from Agent ability; evidence producer, verifier and Owner
attestation differ. Method-specific change-driven validity replaces an arbitrary
universal 24-hour verification ceiling; per-dimension observation freshness stays
separate. The Connector contracts remain provider/platform-neutral with Windows
first; Linux production Connector is deferred beyond Pass 4 and Lighthouse 1.0,
with backend Linux/wire compatibility preserved. D1–D5 are **approved architecture**,
not measured capacity or implementation release. The Machine-local autonomous
Connector owns Session manager/heartbeat/observer/journal/diagnostics independently
of the desktop. Heartbeat is internal, not another deployed service. It cannot
control the independently operated Agent host.

A1/B1/C1 are **approved**, not final-review policy blockers: stable Session-local
UUIDv5/counters, idempotent issuance and bounded nonce/terminal detail; distinct
observer versus Unknown actual Codex context generation with Inconclusive dependent
verification; certificate/installation shared availability failure domain for 1.0,
without Runtime fairness quotas. Independent identity/key/secret/Session/fence/
authorization remain. The exact typed protocol and nine ordered internal slices
are in the client contract/handoff; no alternative scheduler or witness is delegated
to Dot. One coherent implementation PR still requires explicit Issue #75 release.

**Depends on:** Pass 3's authenticated transport, signing, Session and lease rules,
and the selected real Agent integration. Provider/Agent operation stays outside
the Lighthouse backend's execution ownership.

**Implementation boundary:** an autonomous background Connector entry point and a
focused concrete Agent adapter, with inward-owned Runtime Integration contracts
and domain observations. Keep concrete protocol/process operations in an outer
integration package; select its exact package layout with the adapter design,
rather than putting provider SDK types into services or extending `github_api.py`.
Backend owns heartbeat admission/lease renewal, operational-state transitions,
connection projections, manifests, verification provenance and evidence freshness.
Add corresponding Owner runtime details/status UI.

Use the Pass 3 key/Session/fence checks for every renewal and state update. Sample
fresh PG time after locking; a delayed request must not renew an expired Session.
Apply the specified 15-second heartbeat/60-second lease, with the four-miss count
diagnostic only. Busy/draining and loss of Agent context never fabricate connection
validity or release role reservations. Under approved D3, Draining is the independent
Owner participation mode, not a Runtime-reported execution state. Heartbeats do not
prove work progress or refresh capability verification. Future new-work admission
must consume mode atomically; Communication Core remains outside these five passes.

**Migrations:** immutable Agent/Runtime manifest revisions, verification evidence
and justified integration metadata; add operational/last-observation fields to
their actual owners. Enforce revision uniqueness and schema/manifest identity.
Capabilities never grant permissions. Extend restoration to current verification
applicability and ensure restored observations cannot manufacture presence or clear
Draining. Bounded current capture includes mode and capability/result summaries;
the same protected Owner epoch/recovery control remains authoritative.

**Acceptance:** PG renewal/expiry races and lock-wait expiration; separate
Connector failure and Agent-context failure while Connector remains alive;
manifest revision immutability and stale evidence; UI shows unavailable/unknown
honestly. Measure the approved capacity/shared-certificate and
recovery load against actual PG/wire, bounded storage and legacy admission; arithmetic
alone is not performance evidence. Verify issuance idempotency/concurrent duplicates/
restart/pruning, distinct generation/freshness and UI-closed autonomous operation.
Demonstrate the actual Owner-selected Codex integration with correct
Runtime, Session, key, context status and operational reporting. Fakes support
negative-path tests but do not satisfy real integration acceptance. Any controlled
Agent activity needed for the demonstration receives its concrete live approval.

**Handoff:** a real intended Agent participates in Registry presence/status.
No messages, work routing, task execution or automatic handoffs are introduced.

## Pass 5 ProjectRole Assignment and Authorization

**Depends on:** existing Project persistence and Passes 1-4's Owner, identities,
Sessions, lifecycle, audit and integration. ProjectRole is currently domain-only,
so this pass includes the minimal missing role persistence/Owner management.

**Implementation boundary:** ProjectRole models/repository/service/UI as needed,
RoleAssignment identity/history/closure, Owner-controlled atomic reassignment and
a focused application authorization capability participating in its caller's
transaction. Preserve the existing Permission/Message definitions; add no new
permission vocabulary or generic policy engine. Role checks never grant access
to Owner-only administrative endpoints.

Validate the exact Session, originating key, fence, Machine, parent lifecycle,
assignment UID, Project ownership and current permissions at the consequential
operation boundary. Define consistent lock order and retain required serialization
through the mutation; a detached earlier authorization result is insufficient.
Extend Agent/Runtime retirement to close assignments atomically with audit.
Suspension leaves assignments open and reserving both slots; reactivation requires
explicit Owner authority. Machine retirement follows the specification's explicit
closure/reassignment handling and preserves historical identity.

**Migrations:** ProjectRole to existing Project, then RoleAssignment to role/Runtime,
with independent UUIDs, open/closed checks and two partial unique indexes: one open
assignment per Runtime globally, one open occupant per ProjectRole. Enforce
historical identity/closure rules and protect referenced Project history from
deletion. Permission storage preserves canonical enum values. Audit/state commit
together; close the old assignment before inserting its replacement as required
by immediate uniqueness checks.

**Acceptance:** real competing PostgreSQL connections prove both uniqueness rules,
atomic reassignment and audit rollback. Race authorization against assignment,
permission, key and lifecycle changes. Use a test-owned consequential DB witness
inside the same application transaction to establish authorization/mutation
serialization; do not add a production test endpoint or prematurely implement
messaging. Test lifecycle reservation semantics, Project FK/history protection,
Owner management and stale assignment rejection with a still-valid Session.

Complete one integrated Registry acceptance sequence using the real selected
Agent: Owner bootstrap/login, identities, enrollment, Session/presence, role
assignment, reassignment and stale-authority rejection, suspension/reactivation,
revocation and restoration. Perform current specification Section 24.13.1 before and after
reconciliation, including restart during recovery and failed reconciliation.
Preserve existing account/Project/provider workflows and network isolation.

**Handoff:** the complete Agent Registry meets v2.5. Communication Core remains a
separate Owner-directed initiative. Craig approves final acceptance and merges;
the team stops at this milestone.

## Codex and Dot responsibilities

| Work | Codex | Dot |
| --- | --- | --- |
| Technical preparation | Own security/protocol/adapter decisions, dependency contracts, threat boundaries and acceptance criteria; bring consequential changes to Craig. | Check implementability and identify concrete platform/tooling gaps. |
| Pass 1 | Lead review of Owner authentication/custody, trusted local workflow, existing workflow authority, audit atomicity and restore gate; independent adversarial API verification. | Implement the selected Owner/native/API/storage/UI capability and tests. |
| Pass 2 | Review lifecycle semantics, association history and schema boundaries. | Implement registry vertical slices and Owner management. |
| Pass 3 | Own authentication/proxy/signing contract decisions and concurrency review. | Implement enrollment, keys, Sessions, migration and transport against those contracts. |
| Pass 4 | Verify actual intended context, evidence honesty and presence semantics. | Implement the selected Connector, observations, manifests and UI. |
| Pass 5 | Review authorization/mutation concurrency, history and integrated acceptance. | Implement role management, assignments and final integration. |

Dot is the default production implementation owner. Codex examines actual code,
callers, production wiring and transaction behavior, not only test results. Codex
may implement an explicitly assigned bounded component if useful; Dot or another
independent reviewer must then examine Codex-authored work. Codex self-review is
not independent approval. Keep App identities, credentials and checkouts separate;
Craig retains merge and consequential operational authority.

## Verification and migration execution

Follow the existing [verification contract](./__ai__.md#verification-contract).
Use standard unittest, current frontend/Cargo tools and the selected locked stack.
Each pass adds meaningful domain/fake tests and actual PG17 tests for its database
guarantees. Apply migrations to both a fresh database and a populated baseline
upgrade; preserve existing UUIDs, numeric GitHub IDs and token references. Test
transactional migration failure, exact-head readiness, role privileges and
non-destructive upgrade behavior. Runtime tables never appear through startup DDL.

Update the fixed table inventories in persistence/API tests and restore procedures
as each schema expands. Explicitly reapply grants after a no-ACL restore. Test
ordinary application credentials against audit mutation restrictions; an admin
test connection cannot prove least-privilege runtime behavior.

Use disposable PG/Bao data and isolated PKI for automated acceptance. Continue
asserting zero checked-out DB connections during provider/vault calls. Verify actual
Linux/Python 3.15 and native Windows separately. Preserve frontend navigation,
failure/recovery, exact IDs and no-automatic-POST-retry tests. New native broker
commands require Rust checks and actual Windows acceptance, not jsdom alone.

Each pass records checked head, versions, commands, outcomes and any missing
platform evidence. Actual Caddy/TLS and real Agent evidence are required only for
the capabilities they establish; successful fakes do not replace them. Concrete
live activation, host/PKI changes and Owner setup remain separately authorized.
Do not reinstall infrastructure, rotate current secrets, reset saved data or
repeat unrelated live proofs merely to prepare the roadmap.

## Investigation verification

The following focused baseline command ran in the matching checkout on Windows:

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest tests.test_domain tests.test_project_service tests.test_repo_account_service tests.caddy.deployment_checks -v
```

Result: **61 tests passed, zero failures/errors/skips** on Python **3.15.1**.
Installed metadata: Pydantic **2.14.4**, FastAPI **0.165.0**, Uvicorn **0.55.0**,
SQLAlchemy **2.1.9**, Alembic **1.20.1**, Psycopg **3.3.9**. These checks establish
the selected reusable domain/service and structural proxy-test baseline only.
No new Registry behavior exists to test. This investigation did not run the full
PG/Bao/Linux/native suite, inspect protected credentials, or change live services.
No CI result is claimed.

## Approval and next action

Pass 1 is integrated at `f3b693dc1bddc9254dee89acfcf9a43157bd437d` with Alembic
head `20261202_07`. Merge is not independent security-review evidence or live activation.
Preserve the [Pass 1 evidence and limitations](agent-registry-pass1-preflight.md).

Craig's Pass 2 handoff authorizes the persistent Registry, lifecycle, historical
Machine associations and Owner API/UI. Dot implements one coherent feature branch
from verified current development; the [Lead investigation](agent-registry-pass2-investigation.md)
records actual reuse points and baseline checks. Codex independently reviews actual
code, transaction/concurrency behavior and the exact final implementation head.
Craig accepts and merges. The Pass 2 review must examine the inherited Owner/audit
boundaries it consumes; it does not retroactively establish full Pass 1 acceptance.

Live changes remain separately authorized. No Runtime enrollment/authentication,
presence, connectors or role assignments belong to Pass 2. Stop when its PR is ready
for Craig's review; do not start Pass 3 without explicit authorization.
