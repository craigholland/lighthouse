# Lighthouse — Agent Registry, Nodes, and Communication Specification

**Specification version:** 3.0 — MVP contract draft

**Status:** Owner direction consolidated; MVP-01A source contracts proposed for review. Runtime implementation and integration acceptance remain incomplete.

**Date:** 2026-12-05

**Project Owner:** Craig

**Architecture authority:** Craig Architecture

This specification preserves the important principles from [specification 2.5](agent-registry-identity-spec.md), which remains unchanged. [Section 12](#12-preservation-map-from-25) accounts for its major sections. Sections 1–9 describe the architecture; section 10 indexes decisions.

The Owner's later direction recorded in [parent #82](https://github.com/craigholland/lighthouse/issues/82) supersedes the earlier native-process, transport and MessageStatus choices. Lighthouse 2.0/3.0 below are possible future product stages, not specification versions or delivery commitments.

Work proceeds through the approved capability Issues and paired Lead/Implementation assignments. Creating or merging a contract does not claim a running integration. Craig retains approval, acceptance and merge authority.

## 1. Purpose and scope

Lighthouse enables one human Owner to coordinate independently operated Agent Runtimes around a shared Project through configurable ProjectRoles.

The MVP is one Owner, one Machine, one independently running Node and this four-Runtime reference scenario:

| Runtime | ProjectRole |
| --- | --- |
| Codex Runtime A | Lead Engineer |
| Dot Runtime | Implementation Engineer 1 |
| Codex Runtime B | Implementation Engineer 2 |
| Claude Code Runtime | Architect, or another Owner-selected role |

All four contexts operate/authenticate simultaneously with distinct identities, keys, Sessions and assignments. Two Codex Runtimes may share one logical Agent. Simultaneous participation does not require synchronized reasoning or all reporting BUSY. Role titles confer no Owner or merge authority.

### 1.1 MVP outcomes

- Explicit Agent/Runtime registration, credential provisioning and role assignment.
- Real bidirectional Owner/role and role/role communication, attributable replies and retained history.
- Honest delivery/read evidence, connectivity and supported observations.
- Independent Node operation without Backend/frontend when its own dependencies work.
- Straightforward ordinary restart and documented Owner-operated historical recovery.

**Done > Perfect:** this is a functional proof of concept for trusted private use, operated as documented. Prefer simple implementations, existing libraries and manual procedures to speculative frameworks. Verify useful workflows and important invariants with a few meaningful checks, not exhaustive type/edge-case matrices. After three unsuccessful attempts at the same problem, record the unresolved problem, attempts and impact and move to independent work.

The early Codex increment precedes the complete four-Runtime demonstration. MVP-04 establishes common contracts; assembled MVP-12 acceptance follows the required Dot/Claude adapters. Do not introduce a circular dependency by making the early increment wait for its downstream integrations.

### 1.2 Post-MVP direction

| Product stage | Topology | Deferred work |
| --- | --- | --- |
| MVP | One Machine and Node | Inherently Central; no designation mechanism. |
| Lighthouse 2.0 | Home-network Machines using the same Node software | Owner-designated Central, admission and centralized routing. |
| Lighthouse 3.0 | Extend to Owner-provisioned cloud/VPN Machines | Remote trust, reachability, administration and costs. |

A possible later capacity target of 100 Runtimes is not an MVP registration limit, test target or verified claim.

## 2. Domain vocabulary and relationships

These concepts do not each require a table, Service or public API.

| Concept | Meaning |
| --- | --- |
| Owner | Single human administrative authority, independent of Runtime identity. |
| Project | Repository-backed collaboration context with permanent Project UID, Repo Account and GitHub repository association; ACTIVE or INACTIVE. |
| ProjectRole | Configurable Project-scoped identity, responsibilities and Permissions, independent of occupant; no role-specific subclasses. |
| Agent | Logical grouping of Runtimes; no Agent-level operational lifecycle or cascade. |
| AgentRuntime | Independently participating working context with persistent identity and local Node association. |
| Machine | Stable host identity, independent of address, hostname or container lifetime. |
| Node | Independent communications component associated with the Machine. |
| RuntimeSession | Temporary authenticated participation, distinct from Runtime identity, MCP connection, host conversation and SQLAlchemy Session. |
| RoleAssignment | Runtime/role relationship with retained assignment/release history, not a Permission grant or work unit. |
| Permission | Supported discrete operation from one authoritative code catalog. |
| Message | Immutable Project communication between Owner/ProjectRole references. |
| Envelope | Mutable local delivery evidence around one fixed Message; no independent UID. |
| DeliveryReceipt | Lightweight correlated evidence value, not a persistent entity. |
| WorkAssignment | Post-MVP structured work; MVP discusses work in ordinary messages. |

Agent may group multiple Runtimes. Each Runtime occupies at most one role across the installation, and each role has at most one occupant. Reconnect, disconnection, Session expiry and suspension do not release occupancy.

Application-generated immutable UUIDv7 identities use `uid` and `<entity>_uid` foreign keys. Addresses, provider/model names, process IDs and credentials are not identities. Machine and Node identities persist across ordinary restart; Runtime migration is deferred.

### 2.1 Principal verbs

Owner registers, enrolls, assigns, releases, inspects, sends, suspends, reactivates and retires. Runtimes authenticate, report, send, receive and reply within authority. Node accepts, journals, routes, records evidence and recovers responsibilities. Backend manages administration and presents the workspace.

Messages and capability claims never grant authority.

## 3. Component responsibilities and boundaries

### 3.1 Main Lighthouse app

Backend owns Agents/Runtimes, credential authorization, Projects, roles, Permission selections, assignments and administrative lifecycle/audit. Tauri presents Backend through React → IPC → Rust gRPC. It does not manage Docker, speak directly to Node/Redis/MCP, or authenticate as a Runtime.

Backend owns external business/knowledge integrations and provider webhooks. Appropriate HTTP clients perform outbound provider calls. Retain FastAPI narrowly for health, transitional routes and actual future webhook ingress; REST is not the target desktop API.

### 3.2 Lighthouse Node

Node is a separate Python 3.15+ Docker application hosting internal gRPC and the official Python MCP SDK's supported Agent interface. It owns Sessions, heartbeats, observations, messaging, evidence, journal and recovery. It directly accesses PostgreSQL/Redis and must not depend on Backend availability.

Compose owns container start/stop/restart. Settings controls operational ENABLED/SUSPENDED, not container lifecycle. Node does not own Agent reasoning, approvals or arbitrary host execution.

PostgreSQL is mandatory for every Runtime operation, including authentication, Session renewal, heartbeats, submission, delivery and authoritative acknowledgement. When unavailable, readiness is false and only basic diagnostics remain. Stale Redis state cannot establish authority.

### 3.3 Agent host integration

| Platform | Requirement |
| --- | --- |
| OpenAI Codex | Required reference integration. |
| OpenAI Dot | Required. |
| Anthropic Claude Code | Required. |
| LM Studio | First-class local-model Runtime objective under AR-02; bounded mechanism proof precedes implementation acceptance. |
| General Claude Desktop chat | Post-MVP. |

Prove actual incoming working-context delivery, outgoing communication, attributable replies, reliable identity and honest observation limits. Model inference alone is not Runtime participation. Prefer official mechanisms; no GUI automation, simulated keys or terminal scraping.

**Open Decision — OD-01:** host behavior still requires actual integration evidence. MVP-09 selects the official Python Agent SDK for Claude ([7.11](#711-mvp-09a-claude-integration-handoff)). MVP-10 selects the official MCP SDK's event extension through the Owner-approved existing private tunnel/plugin for Dot ([7.12](#712-mvp-10a-dot-integration-handoff)). Slack and the complete mcp-webhook-events package are not selected. The Dot feasibility probe is not real Node/restart acceptance.

Container networking does not provide host executable/stdin access. Node_MS, Node_Mac and Node_Linux share one implementation with actual host-specific adapters/configuration where needed. Do not infer the host OS from a Linux container or introduce a helper without a demonstrated requirement.

### 3.4 State ownership

| State | Writer / authority |
| --- | --- |
| Administrative identities, credential authorization, Projects/roles/assignments | Backend / PostgreSQL |
| Desired Node availability and possession evidence | Node / PostgreSQL |
| Messages, Envelope/evidence history, pending responsibility | Node / PostgreSQL |
| Sessions, current heartbeat and latest observations | Node / Redis, subject to current PostgreSQL authority |
| Conversation wake-ups | Node / replaceable Redis Pub/Sub |
| Agent execution and approvals | Agent host |

Backend and Node compose their own worker-local Sessions/transactions. Node reads necessary current administrative records; it does not rewrite them. Backend consumes Node status/history through its approved APIs instead of duplicating the journal.

## 4. MVP communication contract

### 4.1 Minimum message flow

1. Derive Owner/role sender from authenticated authority and validate Project, role and resource scope.
2. Commit immutable Message, Envelope and responsibility in PostgreSQL.
3. Return the accepted Envelope with PENDING, or DELIVERED when Owner inbox availability commits with acceptance.
4. Publish post-commit conversation wake-ups through Redis Pub/Sub; missed hints recover through PostgreSQL replay.
5. On a Runtime poll, resolve current recipient, Project state, participation, Permissions and connection, then select eligible PostgreSQL pending work. Do not initiate delivery while Node is suspended or Runtime is DISCONNECTING.
6. Persist Runtime, RoleAssignment and attempt correlation before host I/O; finish the transaction.
7. Explicit recipient acceptance establishes DELIVERED in a fresh scope. Explicit active-context consumption establishes READ.

Redis acknowledgement, HTTP success and adapter invocation alone are not recipient evidence. A reply is a new Message with optional reply correlation.

### 4.2 Receipt milestones, evidence, and notifications

| Status | Meaning |
| --- | --- |
| PENDING | Successfully accepted locally in PostgreSQL; no recipient acceptance established. |
| DELIVERED | Recipient explicitly accepted into its supported inbox/environment, or durable Owner history availability. |
| READ | Supported explicit evidence of active-context consumption, or explicit Owner viewing. |

Progression is monotonic: PENDING → DELIVERED → READ. Valid consumption evidence may establish both later milestones. Repeated evidence is idempotent and preserves established timestamps. READ never regresses and does not imply comprehension, agreement, reply or completion.

Use truthful platform-specific evidence; retain DELIVERED when consumption cannot be reliably established. Never infer READ from elapsed time, connectivity, queue retrieval or an unrelated reply.

Return durable acceptance synchronously; deliver later status notifications asynchronously and allow current status queries. Notifications belong to the Owner or originating role, not a former submitting Runtime. Commit evidence before Pub/Sub; missed notifications recover from PostgreSQL. Streaming is a read/notification interface, not another durable broker.

Use bounded streaming/reconnect behavior and an authoritative catch-up cursor that does not skip changes committed while disconnected. Slow readers must not create unbounded buffers; exact APIs belong to the conversation/observation capabilities.

Routine receipts do not initiate reasoning turns or acknowledgement loops.

### 4.3 Addressing and attribution

Allow only Owner → ProjectRole, ProjectRole → Owner and ProjectRole → ProjectRole in one Project. No Runtime-addressed messaging.

Node internally resolves occupants and retains submitting/delivery Runtime and assignment attribution for Owner inspection. Runtime-facing messages/receipts reveal roles rather than other Agents, Runtimes, Machines, providers or models.

Unoccupied roles are valid destinations. Unattempted or definitively unaccepted pending messages follow the role's current occupant. Uncertain/in-flight handoffs stay bound to their attempted Runtime until resolved; never blindly redirect them. Delivered/read messages retain history and are not automatically redelivered.

### 4.4 Runtime-facing interfaces and messaging infrastructure

Lighthouse-owned RPC uses gRPC; Agent communication uses MCP/supported adapters. Both Node interfaces consume the same application behavior and authority rules. RuntimeSession is independent of MCP lifecycle.

Redis supplies Pub/Sub wake-ups and transient Session/presence state. PostgreSQL polling selects pending delivery work. AR-13 explicitly amends OD-05/07 by retiring the unused Redis Streams delivery hints; it does not replace Redis or add a broker. No generic transport/plugin framework, worker framework, cluster or duplicate authoritative store.

### 4.5 Message and Envelope domain models

Message is immutable on creation:

| Attribute | Type |
| --- | --- |
| uid | UUID |
| project_uid | UUID |
| sender | Owner or ProjectRole reference |
| recipient | Owner or ProjectRole reference |
| content | str: plain text/Markdown |
| created_datetime | Timezone-aware UTC datetime |
| reply_to_uid | UUID or None |

Envelope has exactly:

| Attribute | Type |
| --- | --- |
| message | Fixed Message |
| status | MessageStatus |
| accepted_datetime | UTC datetime |
| delivered_datetime | UTC datetime or None |
| read_datetime | UTC datetime or None |

MessageStatus contains exactly PENDING, DELIVERED and READ. No sent_datetime, status_reason or independent Envelope UID. Operational diagnostics live in journal metadata; these objects do not require separate tables/Services.

prepare_message creates the UUID/time and derives sender without persistent preparation. The sender integration/native client retains the complete immutable value before submit_message. Submission revalidates current sender authority. Exact retries return existing state; conflicting reuse of any immutable field is rejected. Unknown submission retries use the original UID/value, never automatic re-preparation.

AR-08A (#183): Prepare returns a validated candidate, not a persisted draft,
reservation, provenance proof or acceptance guarantee. A directly constructed valid
Message may be submitted without Prepare; Submit applies the same current
authority, Project, participant, content and reply checks. After current sender
authority is revalidated, exact UID/all-field equality returns the existing
Envelope; changing any immutable field under that
UID is a conflict. Two fresh UIDs with identical text are distinct send intents.
There is no content-derived identity or general Agent-intent deduplication.

`created_datetime` is the caller-retained creation value, not verified Node
chronology. `accepted_datetime` is Node-owned durable-acceptance time and governs
FIFO/history ordering, with UID only as a stable tie-breaker. Do not relabel
creation as acceptance or use UUID generation order instead. AR-04A/B (#175/#176)
owns the one finite native exact-Submit retry path; AR-08B (#184) verifies its
actual tool callers, candidate/direct-Submit semantics and chronology. After an
unknown result, preserve the complete original Message even if a later retry is
denied; never Prepare a replacement to hide the uncertainty. No second retry
implementation or preparation record is required.

Broadcast, groups, attachments, specialized Message subclasses and structured WorkAssignments are deferred.

### 4.6 Delivery ordering, retries, and cancellation

Deliver FIFO by acceptance order per recipient role. Roles progress independently; review-required pending messages may be bypassed. Busy/disconnected/unoccupied recipients are normal conditions. Preserve original timestamps.

Use at-least-once delivery with deterministic integration-layer duplicate suppression surviving reconnect/ordinary restart. Do not rely on model memory or promise exactly-once execution. Retry uncertainty only against the same eligible Runtime with reliable idempotent acceptance. Otherwise keep PENDING and record review/blocked reasons, correlation and outcomes separately. Permanent failure also remains PENDING with honest diagnostics.

A former occupant may provide authenticated historical evidence correlated to its recorded Runtime/Message/attempt even after assignment closure. It gains no new Project authority. Revoked/unverifiable credentials cannot supply authoritative evidence.

Messages do not expire automatically. Owner cancellation is post-MVP; no cancellation API/UI or additional status is implemented. Future inter-Node SENT/NODE_ACCEPTED custody belongs to a separate post-MVP transport lifecycle.

## 5. Node operation, presence, and journal

### 5.1 RuntimeSession lifecycle

Owner explicitly registers each persistent Runtime. Backend uses cryptography to generate unique keys, initially Ed25519 subject to compatibility. PostgreSQL holds the public key and opaque reference/administrative facts, never a protected-store path or private key.

Rust mediates a one-use, time-bounded, non-cacheable PKCS8 PEM download. Owner manually moves `<runtime_uid>.pem` into:

| Host | Runtime credential directory |
| --- | --- |
| Windows | %LOCALAPPDATA%\\Lighthouse\\credentials\\ |
| macOS | ~/Library/Application Support/Lighthouse/credentials/ |
| Linux | $XDG_DATA_HOME/lighthouse/credentials/, default ~/.local/share/lighthouse/credentials/ |

Private material is temporary Backend memory and a restrictive local file; never React, PostgreSQL, Redis, the GitHub credential store, logs, audit, prompts, Git or images. Use effective Windows ACLs and private Unix directories/files. Lost/uncertain provisioning revokes and replaces; no recovery or automatic installation.

Node issues a fresh short-lived challenge bound to current credentials; the integration signs exact bytes locally. Node verifies proof, freshness and PostgreSQL eligibility, records operational possession evidence and establishes an opaque random Redis Session. Save confirmation alone is not possession proof. Backend owns credential authorization; Node owns proof/Sessions. Exact lifecycle/provisioning mechanics are bounded MVP-02/03 design.

One current Session per Runtime. Heartbeats are programmatic every 15 seconds; 60 seconds without a valid heartbeat expires authority. Reconnect after expiry/revocation requires authentication. No per-heartbeat asymmetric challenge, JWT framework or custom cryptography.

Revocation/replacement invalidates old credentials/Sessions before fresh participation. Preserve Runtime UID; no overlapping generations, CA, protected epochs or seamless migration.

### 5.2 Connection, operational state, and participation

ConnectionState: CONNECTED, DISCONNECTING, DISCONNECTED. Voluntary disconnect stops new Runtime delivery; bounded outstanding handoffs may finish. Ordinary expiry handles interrupted shutdown.

OperationalState: IDLE, BUSY, AWAITING_INPUT, UNKNOWN. No maximum BUSY duration. It does not determine Session validity, administrative authority or inbox acceptance.

Support supported host observations and good-faith reports with timestamps/source. Stale evidence is not current; use UNKNOWN when unreliable. Observation failure does not block otherwise functional heartbeats/messaging.

Runtime lifecycle is ENABLED/SUSPENDED/RETIRED. Suspension invalidates Session authority but retains assignments; explicit reactivation requires fresh authentication. Retirement is terminal and closes assignments. No DRAINING mode or Agent-level lifecycle cascade.

Desired Node availability is ENABLED/SUSPENDED, initially ENABLED. Readiness follows PostgreSQL/schema/identity, Redis/reconciliation and interface checks; unreadable configuration never authorizes operation. Preserve desired suspension on restart.

Node suspension preserves existing Sessions/heartbeats, authorized submissions, historical acknowledgements and Owner inbox. It refuses new Runtime authentication and Runtime delivery. Already-admitted handoffs finish within bounds or retain uncertainty in journal metadata.

### 5.3 Local journal and recovery

PostgreSQL retains complete Message/Envelope history, pending responsibility and sufficient Runtime/RoleAssignment/attempt correlation, times, outcomes and retry facts. It is the sole persistent authority. Redis holds transient participation state and Project-UID notification hints, not delivery responsibility or duplicate Message records.

Retain the original Message UID, attempted Runtime, RoleAssignment and sufficient attempt correlation to validate later acknowledgements even after assignment closure. This metadata does not require a separate delivery-attempt domain entity or prescribed schema.

PostgreSQL loss stops all Runtime operations, including heartbeat/Session processing. Redis loss prevents unverifiable Runtime participation/delivery, while authorized Owner acceptance/history may continue through PostgreSQL. Never fail authority checks open.

After PostgreSQL recovery, verify schema/identities/authority, reload desired mode and conservatively invalidate the Node's stale Sessions/challenges before requiring fresh authentication. If Redis cannot be reconciled, Runtime admission remains closed. Ordinary restart follows the same conservative pattern. No coordinated Redis backup, distributed transaction or persistent outbox subsystem.

Resume eligible pending work directly through normal PostgreSQL-backed Runtime polling; no Stream reconstruction is needed. Unknown handoffs retain correlation and require safe retry/review. Keep orphan or administratively paused Messages in the journal until current eligibility permits delivery.

### 5.4 Expected failure behavior

| Condition | Behavior |
| --- | --- |
| PostgreSQL unavailable | Not ready; diagnostics only, no Runtime operations. |
| Redis unavailable | Runtime operations requiring unverifiable state unavailable; persistent Owner capabilities may remain. |
| Node suspended | Healthy control plane and Owner inbox; no new Runtime auth/delivery. |
| Backend/frontend unavailable | Node continues authorized communication if its own dependencies work. |
| Integration unavailable/busy | PENDING responsibility and honest observations, without blocking unrelated roles. |
| Unknown commit/handoff | Query/reconcile original identity; never infer failure or blindly resend. |

Finite operation waits do not impose Message expiry. Readiness, reachability and process liveness are separate facts.

## 6. Identity, authority, roles, and safeguards

### 6.1 Proportionate local trust

Trusted single-user local deployment assumes good-faith Agents. Hostile local processes, compromised Machines and multi-user threats are outside MVP. No Owner login/password, Windows Hello/WebAuthn, independent Owner Sessions, operation challenges or recovery credentials.

Keep administrative and Runtime interfaces distinct. Runtime registration/authentication never grants Owner authority. Preserve existing security/credential protections.

For native gRPC, the engineering recommendation is a separate protected installation-scoped client credential held by Rust/Backend with verified TLS and loopback exposure; Backend/Node use a separate private service credential. This authenticates possession, not executable attestation. It is not Runtime authentication or an Owner-login subsystem. Exact provisioning remains bounded interface design.

### 6.2 Role cardinality, Permissions, and lifecycle

An enabled Runtime can be assigned while disconnected. Suspended Runtimes cannot receive a new assignment but retain existing occupancy. Retirement closes occupancy; disconnect, observation and Session expiry do not.

Atomic replacement closes and creates assignments in one administrative transaction. Reject an already-occupied replacement without releasing unrelated roles. Keep role Permissions unchanged and history retained.

Permissions belong only to ProjectRoles. Use one code catalog with MAJOR_NOUN.MINOR_NOUN.VERB names, defined/approved incrementally per actual capability. Existing declarations are not working enforcement. No wildcard/inheritance/policy-engine framework or Runtime overrides.

Project operations check authenticated Runtime eligibility, current assignment, Project/resource context, current Permissions and current Project activity. Historical evidence is a narrow recorded-attempt path, not renewed role authority.

**Approved Project inactivity behavior:** soft-delete ACTIVE → INACTIVE, retaining UID, repository association, assignments and history. Refuse new Project Messages, assignments/replacements and delivery. Preserve Runtime lifecycle/keys/Sessions/heartbeats and role occupancy. Permit explicit release and valid historical/read evidence; Owner history remains available. Pending messages remain PENDING with pause diagnostics. Reactivation restores the same identity and resumes only currently eligible safe delivery. Already-admitted handoffs may finish or retain uncertainty; no automatic Runtime suspension/release.

Normal workspace queries show active Projects; direct identity/history and explicit inactive views retain access. Discovery checks both states and offers reactivation rather than duplicate repository registration. Application physical Project deletion is removed by MVP-06; no purging service.

### 6.3 Capabilities and evidence

A declaration, observed fact, supported host behavior and permission are distinct. Present supported limitations honestly. No elaborate capability manifest/verification/evidence machinery is inherited from 2.5.

### 6.4 Administrative audit and protected information

Retain attributable action, actor, resource, UTC time and relevant description for consequential registration, credentials, Runtime/role/Project lifecycle, Permission changes, Node mode and restoration. Actual administrative change/audit commit together where applicable. No private credentials in audit.

Do not duplicate Message/Envelope/assignment history or permanently audit routine heartbeats, API requests and Redis operations.

**GitHub credentials — Owner-approved MVP simplification (2026-12-07):** retain
access/refresh pairs in encrypted local files behind the existing `CredentialStore`
Protocol. Use existing `cryptography.Fernet`, a private persistent Backend-only
directory/volume and one Owner-provisioned installation key stored separately and
mounted read-only only into Backend. PostgreSQL retains opaque references and
administrative metadata, never tokens or the encryption key. Runtime key files
and Node authentication remain separate. OpenBao is deferred beyond MVP; existing
Owner vault data is not automatically exported, migrated or deleted. Loss requires
the existing GitHub reconnect flow. The [credential guide](../credential-storage.md)
pins the small adapter, ownership, restart evidence and recovery boundary.

Backend, Node and Craig use distinct PostgreSQL logins; Alembic uses a separate migration principal:

| Principal | Responsibility |
| --- | --- |
| lighthouse_backend | Administrative reads/writes, including Project state; no arbitrary journal writes. |
| lighthouse_node | Necessary administrative SELECT and Node-owned communication/operational writes. |
| lighthouse_admin | Craig's manual database administration; never an application credential. |
| lighthouse_migrate | Explicit Alembic DDL; never a runtime credential. |

These are working names finalized in MVP-02. Applications are nonsuperusers with schema USAGE, narrow table/column grants and no DDL/ownership/migration inheritance. Audit is append-only for application roles; immutable Message columns cannot be updated. Backend reads Node views through approved APIs. No separate database/schema is required. Do not grant administrative UPDATE merely to obtain Node locking reads.

### 6.5 Ordinary restart versus historical restoration

Ordinary restart recovers pending responsibility and reconstructs replaceable transient state, requiring fresh authentication after lost/reset Sessions.

Historical restoration uses the PostgreSQL backup and local credential procedures: stop Backend/Node; restore; clear transient Redis; invalidate all restored Runtime credentials/Sessions; review authority/assignments; explicitly authorize fresh keys; mark restored pending responsibility for Owner review before delivery; then resume. Re-establish GitHub authorization through reconnect when restored bindings cannot use the current protected token store. Do not automatically rewind GitHub tokens or require a vault restore. Older snapshots must not resurrect revoked Runtime authority or blindly redeliver potentially completed messages.

For the trusted MVP, keep all Runtime adapters stopped and revoke restored keys
through Backend administration while Node remains stopped. Then start Node and
keep it SUSPENDED through review. The Owner must review the entire restored
pending set before enabling delivery; unresolved Projects stay INACTIVE, or Node
stays SUSPENDED. These existing coarse brakes implement manual review without a
per-Message hold/status, fabricated attempt or recovery subsystem. Discard old
conversation cursors and read restored history afresh. Record the restoration in
the existing administrative audit through the Owner-operated maintenance procedure.

This is a manual trusted-owner procedure, not automatic detection of out-of-band restoration. No epochs, special recovery credentials or dedicated recovery service.

### 6.6 Retention and transient operational information

Retain indefinitely:

- Messages, Envelopes and retained evidence.
- Historical RoleAssignments.
- Historical Agent records.
- Historical Runtime records, including retired Runtime records.
- Consequential administrative audit records.

Sessions and heartbeat state are transient; observations retain latest available evidence; diagnostic logs rotate normally. No automated purge, partitioning, archival service or configurable retention framework.

## 7. Application architecture and persistence

Native concepts/errors remain in domain; application Protocols in services/contracts; validated representations in services/models; ORM/repositories in infrastructure. Preserve absolute src.backend imports, explicit injection and meaningful docstrings.

Services own short scopes; infrastructure owns Sessions, commit/rollback and cleanup. Repositories never commit independently. End reads before Redis/provider/host I/O and revalidate in a fresh final scope. Preserve worker affinity, nested rollback-only behavior and uncertain commit reporting. No generic UoW or global/current Session.

Backend/Node share applicable native definitions/contracts/infrastructure, but each composes its own resources. PostgreSQL 17/lighthousedb.public, SQLAlchemy/Psycopg and Alembic remain; no startup DDL or alternate persistent engine.

Project remains permanently GitHub/Repo Account-associated. Lifecycle extends the existing model; ordinary name/description edits do not reassign it. No speculative Project/provider/content abstractions.

### 7.1 Node packaging and lifecycle

Backend and Node are independent Docker containers. Compose manages lifecycle; the Node entry point remains src/backend/services/lighthouse_node/__main__.py. FastAPI health/transitional/webhook and MCP SDK composition do not duplicate application logic. No Windows Service, automatic host helper, process supervisor, LAN expansion or distributed management.

The single Node inherently fulfills Central responsibilities; Node_MS/Node_Mac/Node_Linux are deployment targets of the same software. Existing Caddy health-only scope remains. MVP GitHub storage follows section 6.4 without an OpenBao service.

### 7.2 MVP-01A source contract increment

The first proposed increment is intentionally small:

| Source | Purpose / next consumer |
| --- | --- |
| domain/registry.py | Stable Machine/Node/Runtime definitions for MVP-02A/B. Agent remains unchanged. |
| domain/project.py: ProjectState | Initially vocabulary; MVP-02A adds ACTIVE-defaulted Project.state, MVP-02B backfills storage, MVP-06 adds lifecycle. |
| services/registry_service.py and contracts/registry_repository.py | Initial snapshot and mutation concepts, extended to atomic registration/audit in MVP-02A. |
| services/models/registry.py | Validated registration inputs and snapshot output for RegistryService. |
| services/lighthouse_node/availability_service.py and models/node_status.py | Initial preview, replaced by injected readiness/recovery contracts in MVP-03A; actual probes/listeners supplied in MVP-03B. |
| proto/lighthouse/backend/registry/v1 | Owner registration/snapshot wire boundary. |
| proto/lighthouse/node/administration/v1 | Internal Backend status consumer. |
| proto/lighthouse/common/v1/node.proto | Actual shared Node identity representation. |

The Owner explicitly permits documented temporary stubs/faked values for this concept-establishment phase. MVP-01A introduced registration/status concepts, extended to injected application orchestration in MVP-02A/03A. Native save/Node entry-point stubs stop with explicit errors. Concrete adapters and real listener/file/database evidence belong to the B increments; source-contract checks alone do not enroll or authenticate an actual Runtime.

MVP-02A finalizes public mutation, key/download lifecycle, authority/audit and write Protocols; MVP-02B supplies adapters. MVP-03 establishes the actual Node process/checks. Do not build unused contracts for all later Services. Eight working Service responsibilities remain Registry, RuntimeCredential, ProjectParticipation, RuntimeParticipation, Messaging, Delivery, Conversation and NodeAvailability.

Wire UUIDs use canonical strings and are translated at adapters. Absent/invalid fields are rejected, not authority defaults. Map genuine absence to NOT_FOUND, input to INVALID_ARGUMENT, current eligibility to FAILED_PRECONDITION/PERMISSION_DENIED, dependency failure to UNAVAILABLE, and stub methods to UNIMPLEMENTED; preserve uncertain outcomes. No generated type enters Domain/Service code.

Buf v2 STANDARD/FILE checks plus pinned grpcio-tools and tonic/prost generation are the small build direction; no Bazel/registry service. Generated bindings are build output. requirements-contracts.lock and the isolated tools/contract-smoke Cargo lock pin development-only generators; application runtime locks and Tauri dependencies are unchanged.

Run tools/check_contracts.py for an actual Python → Rust → Python synthetic, unready status round trip and generated API compilation. This proves schema/language agreement, not live gRPC/MCP, Docker, durable state or Agent communication.

### 7.3 Bounded Codex readiness evidence

On KEVEN (Windows), installed codex-cli 0.173.0-alpha.4.1 returned a successful
JSON-RPC `initialize` response to a local `codex app-server --listen stdio://`
child process with a temporary empty Codex home. The process exited on EOF.
No account, thread, Agent/model turn, or real Runtime credential was used.
The MVP-01A generated schemas and [App Server documentation](https://developers.openai.com/codex/app-server/)
identify `thread/resume`, `turn/start`, and `turn/steer` as candidate operations,
not evidence that Lighthouse has reached or delivered to an intended context.

**Container-to-Windows-host input remains unresolved.** The supported stdio
path connects the process that launches Codex to that child, not a separate
Node container to a Windows Codex process. The documented Unix socket is a
local endpoint; no supported Windows-container crossing was demonstrated.
TCP WebSocket is documented as experimental and unsupported, so no listener
was started or selected. A Docker host address alone would not establish a
supported App Server transport.

**Runtime-side signing and heartbeats remain unresolved.** The
[Codex MCP documentation](https://developers.openai.com/codex/mcp/)
describes Codex as an MCP client and lists transport authentication options;
it does not establish a built-in Lighthouse challenge signer or a 15-second
heartbeat independent of reasoning. No signer, host helper, or key transfer
was implemented or tested. A host-owned integration would need separate
design and approval if no supported native mechanism can satisfy this gap.

Carry both gaps forward explicitly; do not infer Runtime authentication,
working-context delivery, attributable reply or DELIVERED/READ from a schema
build or initialize response. No additional transport or real-turn trial was
run in MVP-01B.

### 7.4 MVP-02A enrollment handoff

`RegistryService(repository, transactions, audit)` owns `snapshot()`, `initialize_local_installation(request, owner=...)`, `register_agent(request, owner=...)` and `register_runtime(request, owner=...)`. Machine/Node creation is atomic and single-installation; UUIDs are application-generated. Registration and audit share one transaction. Agent remains a logical grouping; a new Runtime is ENABLED with no credential or proven participation.

`RuntimeCredentialService(repository, transactions, audit, keys, downloads, proof=..., clock=...)` owns:

| Operation | Contract |
| --- | --- |
| `issue(runtime_uid, owner=...)` | Generate outside SQL; lock/revalidate Runtime; revoke prior credential and atomically save new public authority/audit. Return native-only CredentialIssue. |
| `redeem(CredentialRedemption, owner=...)` | Consume once, check current Runtime/credential, return CredentialDownload to Rust only. |
| `confirm_saved(runtime_uid, credential_uid, owner=...)` | Idempotently record native save; never establish possession. |
| `revoke(runtime_uid, owner=...)` | Revoke current credential and clear its Runtime reference atomically; no Node availability dependency. |
| `summary(runtime_uid)` | Query Node evidence outside SQL, then revalidate the credential reference. Missing evidence is UNKNOWN/AWAITING_PROOF, never inferred PROVEN. |

Use Ed25519 public SubjectPublicKeyInfo DER and private PKCS8 PEM through the established [cryptography interfaces](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/). Composition shares one RuntimeCredentialDownloads execution buffer across worker-local Services: 16 pending slots, five-minute expiry and one-use redemption, with no database Session. Restart, unknown commit, expired/full buffer or interrupted save requires inspection/explicit replacement; never silently repeat issuance or recover a key. Runtime UID remains unchanged.

RegistryService/RuntimeCredentialService consume RegistryRepository and AdministrativeAuditRepository; RuntimeCredentialService also consumes RuntimeKeyGenerator and optional RuntimeProofReader. MVP-02B implements PostgreSQL/cryptography; MVP-03 supplies Backend-to-Node proof queries. Backend owns public credential authority; Node owns proof. Every Runtime operation checks current PostgreSQL credentials/eligibility, so revocation works despite stale Redis entries.

Native gRPC authentication uses an installation-scoped bearer credential over verified TLS, held in protected Rust/Backend configuration. Backend/Node use a distinct service credential. These are infrastructure credentials, not Owner Sessions or Runtime keys. Authority comes from verified metadata, never a request Boolean. Keep existing HTTP protections and Caddy's health-only limit; no real deployment credentials in tests.

`backend.runtime_credentials.v1` exposes the five operations to Rust. The native command contract is `enroll_runtime_credential(runtime_uid: String) -> Result<CredentialSaveResult, String>` (async), currently an explicit error-only stub. Dot implements Issue → Redeem → restrictive save → ConfirmSaved. Handles/private bytes never cross React IPC. Its result is the whitelist in `src-tauri/src/credential_enrollment.rs`: Runtime UID, credential UID, basename and `saved_awaiting_authentication`. No automatic installation or temporary key files; a cancelled/uncertain save requires explicit replacement.

RegistryNotFoundError maps to NOT_FOUND; RegistryConflictError/download unavailability to FAILED_PRECONDITION; key/dependency failures to sanitized UNAVAILABLE. Preserve uncertain commits as `lighthouse-outcome-unknown: true` trailing metadata and disable automatic mutating-RPC retries. Concrete adapters, IPC serialization, effective grants and filesystem protection remain MVP-02B work. The [PostgreSQL handoff](../postgresql.md#mvp-02b-registry-persistence-handoff) defines schema/grant responsibilities. Project.state and ACTIVE backfill leave existing HTTP fields stable; soft-delete operations remain MVP-06.

### 7.5 MVP-03A minimum Node handoff

The Node uses the same native registry/credential definitions. `RuntimeAuthority` is a fresh PostgreSQL projection; `RuntimeChallenge` and `RuntimeSession` are transient values, not SQL entities. Node owns proof timestamps, Sessions and mode; it reads Backend administration without rewriting it.

`RuntimeParticipationService(node_uid, repository, transactions, presence, verifier, availability, clock=...)` provides:

| API | Semantics |
| --- | --- |
| `begin_authentication(runtime_uid)` | Current ENABLED Node/Runtime/key; issue a one-use 60-second Redis challenge. |
| `authenticate(RuntimeAuthentication)` | Consume challenge once; verify Ed25519 outside SQL; revalidate and record current key possession; create one opaque 60-second Session; revalidate after Redis admission. |
| `get_access(token)` | Check PostgreSQL readiness, resolve this Session, then check current Runtime/key authority. No other Runtime identity or Project authority is granted. |
| `heartbeat(token)` | Programmatic 15-second client interval; atomically renew only the current token for 60 seconds. Expired/replaced/revoked tokens cannot renew. |
| `disconnect(token)` | Mark DISCONNECTING without extending expiry; delivery later respects that state. No shutdown negotiation. |

The integration signs the exact challenge payload with its manually provisioned local key. Payload binds the fixed `lighthouse.runtime-auth.v1` context, Runtime/credential/challenge UUID bytes and random nonce. Session tokens stay outside ordinary Agent text/logs. MCP connection IDs never establish Lighthouse Session authority.

`NodeAvailabilityService(repository, transactions, presence, process)` provides read-only `get_status()` and `get_possession(runtime_uid, credential_uid)`, plus explicit `reconcile()` for startup/recovery. Composition shares NodeProcessState, not Sessions. Initial stored mode is ENABLED; missing configuration remains unknown. Healthy SUSPENDED permits existing Session/heartbeat work and denies new authentication. Runtime suspension/retirement/current-key changes deny access; MVP-06 adds administrative lifecycle operations and their required Session invalidation before reactivation.

Startup must verify schema/local identities, clear this Node's stale Redis Sessions/challenges and start actual listeners before readiness. PostgreSQL failure closes all Runtime operations before Redis work. After dependency loss, the simple MVP recovery procedure is restore dependencies, restart Node/reconcile, and freshly authenticate Runtimes. Status queries never reset Sessions. Redis failures are unavailable, not successful empty results. Do not add a recovery daemon, protected epoch, distributed lock or authority fallback.

Consumers/implementations: NodeRepository → NodeAvailabilityService/RuntimeParticipationService (MVP-03B PostgreSQL); RuntimePresence → those same Services (Node-scoped Redis expiry/atomic operations); RuntimeSignatureVerifier → RuntimeParticipationService (established cryptography). No crypto/Redis call holds a database transaction. Node proof updates are conditional on current Runtime/key eligibility, with no administrative UPDATE grant for locking reads. The existing credential proof column and Node mode suffice; no additional tables or persistence framework.

`node.runtime.v1` exposes programmatic authentication/access/heartbeat/disconnect. `node.administration.v1` exposes status/current proof to the protected Backend service, supplying RuntimeProofReader's actual remote implementation. Translate RuntimeAccessDeniedError to UNAUTHENTICATED or PERMISSION_DENIED as appropriate, unavailable dependencies to UNAVAILABLE and malformed values to INVALID_ARGUMENT. Use finite RPC deadlines (five seconds initially), no payload/secret logging and no automatic authentication replay.

The SDK's standard Streamable HTTP interface uses the same RuntimeParticipationService through supported [token-verification hooks](https://py.sdk.modelcontextprotocol.io/run/authorization/); it does not implement custom MCP frames or an Owner/OAuth subsystem. Native gRPC handles programmatic key proof/heartbeats independently of model reasoning. SDK/server composition and Python 3.15 compatibility are bounded MVP-03B checks. This does not resolve the unsupported Codex host path recorded in section 7.3 or implement messaging/observations/Settings controls. The [Docker handoff](../docker.md#mvp-03b-node-composition-handoff) defines the concrete container boundaries.

### 7.6 MVP-04A conversation handoff

This increment supplies native behavior and injected orchestration; MVP-04B
supplies concrete persistence, adapters, listeners and the working demonstration.

| Source / API | Responsibility / next implementation |
| --- | --- |
| domain/message.py | Immutable seven-field Message; Owner/role Participant; fixed-Message Envelope; exactly PENDING/DELIVERED/READ and monotonic idempotent milestone methods. |
| domain/role_assignment.py; ProjectParticipationService.create_role/assign/snapshot | Retained occupancy; Backend write/audit transaction; reject either occupied side and new inactive/disabled participation. No implicit reassignment or Agent lifecycle. |
| lighthouse_node/messaging_service.py: prepare_message/submit_message | Derive sender; prepare UUID/time without persistence; retain complete value before submit; fresh authority and exact duplicate equality; confirmed commit precedes conversation wake-up/positive result. Owner inbox acceptance also establishes DELIVERED. |
| MessagingService.acknowledge/owner_read | Validate current-key historical Runtime/Message/correlation evidence or explicit Owner viewing. Preserve closed assignment attribution and established timestamps without restoring former role authority. |
| lighthouse_node/delivery_service.py: take_next; infrastructure/adapters/runtime_delivery.py: deliver_to_host | Commit Runtime/assignment/correlation metadata before returning an outward-polled offer; native host function validates correlated gateway evidence outside SQL. Initially never repeat an attempted handoff; MVP-05 completes retries/recovery. |
| ConversationService.owner_history/runtime_history/sent_status/project_context | Bounded retained snapshots/status and role directory, with internal attribution only for Owner inspection. Full streaming/catch-up remains MVP-07. |
| contracts/project_participation.py; contracts/communications.py | Current administrative reads, Backend-only role writes, Node-owned journal, Redis UID hints and supported RuntimeGateway. All SQL ports share the worker's TransactionManager; repositories do not commit. |
| common.communication.v1; backend.participation.v1; backend.communications.v1; node.messaging.v1 | Concrete shared values, Owner administration/proxy and Runtime messaging. Node Owner RPC requires the Backend service credential; Runtime RPC uses current Session bearer metadata. No request Boolean grants authority. |
| conversation_contracts.rs; api/communications.ts | Native IPC whitelist and seven typed invoke names for Dot's Rust client/React conversation surface. No key/token reaches React; no UI-to-Node connection. |

Runtime permission checks use the exact current role for sending, reading and
Project context. Each attempted handoff retains whether `message.acknowledge`
was granted; this limits explicit Agent receipts through `Acknowledge`, including
legacy DELIVERED and READ. Native host DELIVERED confirmation instead matches
the previously admitted attempt as defined in Section 7.15; it grants neither
READ nor current role authority. Sender/recipient must belong to one Project;
Runtime conversation values omit other Runtime/assignment identities. Content
is limited to 16,384 characters; message-capable RPC/MCP boundaries use a finite
256 KiB request limit and ordinary finite deadlines (20 seconds initially).
Carry a finite 16 MiB response limit through Node, Backend, native Rust and the
Runtime client, configuring both sides of each gRPC hop. Bound MCP output too.
If a snapshot exceeds the byte cap, return a sanitized read-size error so the
caller can request fewer records; never silently discard attribution/history.
These bounds are declared in services/models/communications.py. Use the existing
prost-types Timestamp Display/FromStr for native RFC3339 conversion.
The participation port's `get_project_state(project_uid) -> ProjectState | None`
uses the existing uid/state column grants; Node does not reconstruct a full
Project or read its repository/account association to check activity.
Preserve unconfirmed commit/transport outcomes through the Backend proxy and
native `CommunicationFailure.outcome_unknown`; the Owner retains the original
Message and uses inspection/identical retry rather than automatic preparation.

The [PostgreSQL handoff](../postgresql.md#mvp-04b-communications-persistence-handoff)
defines the three new tables, JSONB journal metadata and narrow grants. FIFO is
the recorded acceptance order, with UID as a stable timestamp tie-breaker.
One adapter polls serially per Runtime; roles progress independently. Redis
failure cannot retract committed Owner acceptance. An unoccupied role is durable
pending responsibility; enqueue when occupied, without circulating orphan UIDs.

**OD-01 bounded implementation direction approved by Craig on December 6, 2026
(Pacific):** the Codex adapter is manually launched per Runtime on the host, controls its own Codex
App Server child over supported local stdio, and connects outward to Node TLS
RPC. It owns local key signing, the single Lighthouse Session and the
programmatic heartbeat; an official-SDK stdio MCP bridge shares that
authority for Agent-facing tools. No host listener, automatic helper/service,
desktop-chat attachment or experimental WebSocket is selected.

The adapter starts/resumes a dedicated, retained Codex thread. Poll only while
that context is idle; otherwise leave input pending and continue heartbeats.
Submit input with `turn/start`, including the original immutable Message and
opaque correlation. A successful request alone is not DELIVERED: establish the
exact UID/value in that intended thread's supported user-input event/history.
READ requires the Agent's explicit `lighthouse_acknowledge_read` tool call from
active context. Never infer consumption from a reply. Busy/approval handling is
bounded deferral, not automatic approval or turn steering.

Use official-SDK tools `lighthouse_project_context`, `lighthouse_prepare_message`,
`lighthouse_submit_message`, `lighthouse_acknowledge_read`,
`lighthouse_sent_status` and `lighthouse_conversation`. Node HTTP calls the same
Services; the host stdio bridge only translates to authenticated Node gRPC.
Preparation/submission tools expose the complete immutable value, never Session
tokens. The bridge does not authenticate a second Session. Pass its token through
the child environment and an allowlisted MCP `env_vars` name, never inline in
App Server config, prompts, tool arguments/results or persisted logs. The private
key stays in the native adapter; it is not passed to Codex or its MCP child.

Retain the thread identifier in private operator configuration and use that same
thread on ordinary restart. Deterministically inspect supported retained input
history for the exact Message UID/value before another host submission. Missing,
incomplete or unreadable history is uncertainty, not permission to repeat.
Do not reset, revert or share the managed context behind the adapter. Session
loss uses the existing restart/reauthentication procedure; start the child with
the fresh Session environment and resume the retained context. No automatic
host supervisor or additional local message datastore is required.
After reconnect, historical acknowledgement uses that new current authenticated
Session plus the original Message UID/attempt correlation; it creates no new
handoff, role assignment or Project authority.

A disposable, empty-home probe on December 6, 2026 (Pacific), using installed
Codex 0.173.0-alpha.4.1 and official Python MCP SDK 2.3.0, created an isolated
ephemeral context and discovered the SDK tool catalog over local stdio. No
account, model turn or Runtime key was used. This narrows local protocol wiring;
it does not establish container-to-host delivery, signing, heartbeat, receipt
evidence or a working collaboration. The earlier evidence limits in Section 7.3
remain applicable until MVP-04B provides real evidence. Use normal Codex account
authentication through Codex itself for the live demonstration; never inspect or
copy protected account credentials into automated fixtures. Use disposable
Lighthouse keys/data and read-only demonstration workspaces. Dot consumes the
exact merged #102 inventory and the [capability acceptance outline](https://github.com/craigholland/lighthouse/issues/86);
#104/105 retain the working MVP-04 prerequisite.

### 7.7 MVP-05A delivery reliability handoff

The Stream-specific queue/reconstruction portions of this original handoff are
superseded by [AR-13](#722-ar-13a-journal-driven-delivery). Persisted retry,
uncertainty, attribution and receipt guarantees remain in force.

This consumed increment follows merged MVP-04 (`f3a0167`). It preserves the
immutable Message, mutable Envelope and exactly PENDING/DELIVERED/READ. It adds
operational metadata and bounded recovery, not an Attempt entity or retry framework.

| Source / consumer | Contract and responsibility |
| --- | --- |
| `domain/communication.py` | `HandoffOutcome` is UNCERTAIN, NOT_ACCEPTED or PERMANENT_FAILURE metadata. `DeliveryAttribution` retains original identity/correlation and opaque host context, plus idempotency declaration, offer count, latest offer time, retry time and one explicit retry request. `can_retry`, `reported` and `reoffered` own deterministic policy. |
| `lighthouse_node/delivery_service.py` | `report_outcome(HandoffReport, token=...) -> Envelope` validates current authenticated Runtime and the exact latest correlation/count; stale negative evidence cannot describe a later offer. `request_retry(UUID, owner=...) -> Envelope` durably requests one safe extra offer. `recover(limit=100) -> int` rebuilds eligible hints after its SQL scope ends. Supply the existing `MessageQueue` through keyword injection. |
| `services/contracts/communications.py` | Existing journal adds `pending(role_uid, limit=100, after=None)`, `pending_recovery(limit=100)` and `save_delivery(JournalEntry)`. Existing queue adds `take_hints(limit=100)` and `rebuild(tuple[UUID, ...])`. SQLAlchemy and Redis adapters implement these in B; no new Protocol or entity. |
| Protobuf / native | Runtime `TakeNextRequest.idempotent_acceptance` is a programmatic integration guarantee, default false. `DeliveryOffer.offer_count` and authenticated `ReportOutcome` correlate current negative evidence. Owner-only Node `RequestOwnerRetry` and Backend `RequestRetry` return Envelope; native `request_project_message_retry(String)` is an explicit error-only placeholder for B to wire/register. No Agent retry tool or internal worker RPC. |

An outstanding handoff has a 120-second deadline. Known non-acceptance uses fixed
5/15/60-second retry delays; uncertainty never shortens its current deadline.
Allow three automatic offers. At that bound keep PENDING with visible review
diagnostics; an explicit Owner request may authorize one further **safe** offer.
That request is consumed by the next offer; a later distinct Owner request may
authorize another safe offer, without restarting an automatic loop. This is not
a lifetime four-offer limit or automatic Message expiration.
Permanent failure, missing idempotency, changed uncertain occupancy, active
handoff/deadline or current administrative ineligibility cannot be overridden.
These are ordinary MVP defaults, not a configurable retry framework.

**Exact input and attribution:** an uncertain retry retains the original Message,
Runtime, RoleAssignment, original host context and correlation. The integration's changing `offer_count`
is bookkeeping only: B must exclude it from the canonical `LIGHTHOUSE_INPUT`
text so retained input comparison is stable. Its RuntimeGateway recognizes the
exact existing input without starting another Agent turn. Negative reports echo
the counter and are rejected if stale; valid positive late acknowledgements keep
their original contract. Definitive non-acceptance can follow a role to a new
occupant, adding attribution without erasing earlier history. Carry the bounded
offer count forward when creating that new correlation.

The adapter supplies its actual `host_context_ref` programmatically on TakeNext;
Codex uses its dedicated retained thread identifier. This opaque journal fact is
internal/Owner-only, not a new identity, credential or authority mechanism. An
uncertain retry requires a nonempty match to the original context. A newly
created context's empty history cannot prove that the previous context never
accepted input, even when Runtime and RoleAssignment are unchanged.

**B implementation:** change `take_next` from unattempted-only selection to a
bounded, locked `pending` batch in acceptance/UID order. Evaluate native policy,
bypass review-required rows, revalidate current Session/role/Project/Node authority
and read permission, then commit attribution before returning an offer. Current
TakeNext idempotency declaration must agree before retrying uncertainty. Keep
different roles independent. Advance past review-only pages with the exclusive
`after=(accepted_datetime, uid)` keyset boundary; row 101 must not be stranded
behind a full held-only page. This internal selection is not MVP-07's public
conversation cursor. `requires_review` distinguishes bypassable review work from
an ordinary outstanding/backoff wait: the latter waits at the head of its role
until eligible, preserving FIFO without impeding other roles. Do not infer
capability from provider/model labels.

Persist the added fields inside the existing PostgreSQL journal JSONB, with
conservative defaults for old records (UNCERTAIN, no idempotency guarantee,
count one, missing host context, deadline derived from original time). Preserve milestones and all
previous correlations/closed assignments. No additional tables, schema ownership,
database role or transaction manager is introduced. B replaces initial-only
`record_handoff`/`next_unattempted` consumption as needed, preserving their callers
until the new path is wired.

Consume bounded Redis Stream UID hints outside SQL. Hint acknowledgement is
internal observation, never delivery evidence; polling still consults PostgreSQL
when hints are empty, duplicated, trimmed or consumed by another role. Rebuild
bounded eligible hints at explicit startup/recovery. Keep orphans in PostgreSQL;
newly occupied roles discover them through authenticated polling. Do not add a
background recovery service or continually circulate unavailable work. Existing
dependency-loss recovery remains restore dependencies, restart/reconcile Node,
and fresh Runtime authentication.

A implements native policy, report/retry/recovery orchestration and synthetic
checks. B supplies journal mappings/conditional writes, actual eligible handoff,
queue consumption/reconstruction, integration result reporting, safe fixed
diagnostics and minimal native Owner retry UI. B must not change the six approved
Agent tools or MessageStatus. Scope/expected observations are the finalized
[MVP-05 acceptance outline](https://github.com/craigholland/lighthouse/issues/87).
Run the existing contract checker and focused delivery/communication tests;
actual PostgreSQL/Redis/interrupted-host demonstrations belong to B.

### MVP-05B operation and verification boundary

- The Owner can open **Message details** on an attempted PENDING message to
  inspect the latest outcome, offer count and retry time. **Request delivery
  retry** asks the Node for one safe offer; it does not resubmit the Message.
  The server can refuse while a handoff is active, the current assignment is
  unsafe, or eligibility cannot be proved. If the request outcome is unknown,
  refresh history before requesting another offer.
- Start/reconcile Node using the existing pilot configuration. It reconstructs
  a bounded UID-only hint batch. Polling always checks PostgreSQL for the
  current role, so a missing hint does not discard custody or reorder work.
  Orphans remain pending and become discoverable when assigned.
- Reopen the same dedicated Codex context for an uncertain reoffer. A new
  context cannot prove acceptance for the original one. Exact retained input
  can establish DELIVERED without a new turn; it cannot establish READ.
  No claim of exactly-once model execution is made.

### 7.8 MVP-06A lifecycle handoff

Complete lifecycle through existing Services; preserve the approved inactive-Project
policy and Runtime identity/Session/working-context distinction. No Agent cascade,
physical Project removal, extra entity or authentication framework is introduced.

| Source | Consumed contract |
| --- | --- |
| `domain/registry.py`, `project.py`, `role_assignment.py` | Native idempotent lifecycle transitions; terminal Runtime retirement; retained Project deactivate/reactivate and assignment release. Runtime `lifecycle_changed_datetime` is an ordinary administrative change/CAS fact, not an authentication epoch or identity. |
| `RegistryService` | `suspend_runtime(UUID, owner=...)`, `reactivate_runtime(UUID, owner=...)`, `retire_runtime(UUID, owner=...)` return RegistryView. Suspension retains key/occupancy; retirement revokes the key and closes occupancy with atomic audit. Reactivation requires confirmed Node cleanup. |
| `ProjectService` | `delete(UUID, owner=...) -> None` soft-deactivates; `reactivate(UUID, owner=...) -> ProjectModel` restores the same identity. Inject the shared audit port for lifecycle; repeat desired state is a no-op, missing identity remains ProjectNotFoundError. ProjectModel retains state internally while existing HTTP metadata output stays unchanged. |
| `ProjectParticipationService` | `release(assignment_uid, owner=...) -> RoleAssignment` is idempotent, including inactive Projects. `replace_assignment(RoleAssignmentReplace, owner=...)` validates expected_assignment_uid and free ENABLED candidate before atomic close/insert/audit. Stale replacement conflicts; inspect the snapshot. |
| Existing persistence ports | ProjectRepository adds locking `get(..., for_update=True)` and `save_state(Project)`; the physical delete port is retired. ProjectParticipationRepository adds Backend-only locking reads, retained `get_assignment` and `save_assignment` closure. Repositories share the Service transaction and never commit or perform external I/O. |
| Node application/ports | RuntimeSessionControl.clear_runtime_authority(UUID, suspended_datetime) is consumed by RegistryService outside SQL. RuntimePresence.clear_runtime(UUID) removes only that Runtime's transient Session/challenges. One shared NodeProcessState.authentication_lock serializes BeginAuthentication/Authenticate and clearing; ordinary messaging/heartbeats use no such guard. |
| Protobuf/native | Existing registry service adds Suspend/Reactivate/RetireRuntime. Participation service adds Release/ReplaceRole and GetProjectLifecycle/DeactivateProject/ReactivateProject. Protected Node administration adds ClearRuntimeAuthority with exact Runtime/transition echo; stale transition is FAILED_PRECONDITION. Rust ProjectLifecycle and typed communications IPC command names are the next native consumers; B wires/registers them. |

**Reactivation sequence:** Backend commits SUSPENDED/audit before optional
post-commit cleanup. Before enabling, it requires Node to verify the exact
SUSPENDED transition and clear old Sessions/challenges under the shared guard,
draining earlier authentication. Backend then locks/rechecks the same transition
and current credential in a fresh scope before ENABLED/audit commits. Unavailable
Node leaves it SUSPENDED; a changed transition conflicts. Repeated activation of
ENABLED must not clear its new Session. A delayed clear against ENABLED or a
different transition is refused. get_access confirms the same token is current
in Redis again after its SQL authority check; no SQL scope spans Redis or Node I/O.
Each actual transition timestamp must advance under the Runtime row lock; a
repeated/backward clock value conflicts rather than reusing a transition identity.
Repeated desired state remains a no-op. B's migration backfills a timestamp for
existing SUSPENDED rows without changing their lifecycle, enabling ordinary recovery.

Backend assignment locking order is candidate Runtime, Project, expected assignment.
Immutable retained roles need only a read. Retirement takes Runtime then assignment.
Node retains narrow read grants on
administration. Communication/delivery admission is its fresh current-authority
check in the finite journal transaction; an administrative change after admission
does not undo already admitted work. Inactivity is explained from current Project
state without bulk rewriting Node-owned journals. Existing exact historical
acknowledgements after role closure retain attribution and confer no new role authority.

A implements native policy/orchestration, Project state persistence and compatible
locking reads, with focused checks. B adds
the Alembic-managed `agent_runtimes.lifecycle_changed_datetime` column and all
registry/participation/Node mappings; retained assignment closure persistence; targeted
Redis clearing; protected Node/Backend/native wiring and minimum Owner controls.
Use existing key issue/revoke mechanisms. Application physical Project deletion
is removed; preserve repository uniqueness and administrative audit atomicity.
The [MVP-06 outline](https://github.com/craigholland/lighthouse/issues/88) defines
actual disposable PostgreSQL/Redis/TLS and relevant native evidence. No repeat
model turn is needed to prove unchanged Codex integration; broader workspace
transport migration remains MVP-11.

### 7.9 MVP-07A conversation replay handoff

Use latest-record upserts from the existing journal, not a second event log.
The PostgreSQL adapter assigns a fresh BIGINT sequence revision to every persisted
Message/Envelope or operational-metadata change. Every journal-write transaction
first calls `serialize_changes()` to take one native PostgreSQL transaction-scoped
advisory lock, **before any Message row lock**. Allocate revisions under that lock;
release only at commit/rollback. Rollback gaps are valid; later revisions cannot
commit past earlier work. This serializes short database writes, not delivery or
host I/O. Reads/waits hold no such lock. No locking framework or new table is needed.

| Source | Consumed contract |
| --- | --- |
| `domain/communication.py` | JournalChange(revision, entry) and JournalPage(changes, next_revision, has_more) are lightweight native query values, not persistent entities. Message/Envelope and monotonic PENDING/DELIVERED/READ remain unchanged. |
| `CommunicationsJournal` | `serialize_changes() -> None` is consumed first by every MessagingService/DeliveryService write scope. `changes(project_uid, participant_or_None, after_revision, limit) -> JournalPage` is consumed by ConversationService in read-only scopes. Failure is PersistenceError; absence is an empty page only for an existing authorized Project. |
| `ConversationService` | `owner_changes(project_uid, owner=..., cursor="", limit=50) -> OwnerConversationChanges`; `runtime_changes(project_uid, token=..., cursor="", limit=50) -> RuntimeConversationChanges`; `wait_for_changes(project_uid, timeout_seconds=5) -> None` runs outside SQL. Existing snapshots/status/context remain usable. |
| `ConversationWakeups` | `publish(project_uid) -> None` after confirmed commit, consumed by MessagingService/DeliveryService; `wait(project_uid, timeout_seconds) -> None` consumed by ConversationService. Redis Pub/Sub contains only Project UID hints. DeliveryUnavailableError never loses journal state; wait failure has bounded backoff before another poll. |
| Protobuf/native | Existing Node messaging adds role-safe GetChanges and protected GetOwnerChanges/WatchOwnerChanges. Backend communications adds GetChanges/WatchChanges. Common OwnerConversationChanges contains attributed entries; Runtime responses contain only Envelopes. Rust ConversationChanges and TS getProjectChanges/watchProjectConversation/stopProjectConversationWatch declare the next IPC consumers; B registers/wires them. |

**Page/cursor:** read a committed Project high-water revision, then select matching
current rows above `after` through that boundary in revision order, at most limit+1.
While more remain, advance only through returned rows; otherwise advance through
the high-water. A row updated beyond that boundary appears next time. No Message
is physically deleted. Empty cursor starts complete bounded replay, including
inactive history. Apply upserts by Message UID before retaining `next_cursor`;
intermediate updates may coalesce because current rows preserve all milestones.

The opaque `1.<view fingerprint>.<decimal revision>` query cursor binds to Project
and Owner/current assignment without exposing assignment identity. Revalidate current
Session/role/permissions on each Runtime page. Changed view or future revision raises
ConversationResetRequiredError, mapped to FAILED_PRECONDITION; replay from empty.
Malformed input is INVALID_ARGUMENT. A cursor is never authority. Missing Project
is NOT_FOUND; unverifiable access/storage is never an empty successful page.

Bound each Owner stream to 60 seconds or its earlier deadline, one bounded page
in flight, and at most five seconds between authoritative polls. End SQL before
Pub/Sub/network waits; propagate cancellation. Native keeps one selected-Project
watch, cancels on navigation, and reconnects with the last applied cursor. Lossy
wake-ups recover by polling/replay; no automatic Agent reasoning or receipt loops.
The native IPC bridge relays at most one page per watch invocation, then closes
that stream. React applies the page before rearming with its retained cursor;
successful Channel.send alone must not advance the UI's applied cursor. This
keeps IPC backpressure explicit without another acknowledgement protocol.
The Backend must serve an admitted idle watch without occupying the serialized
unary path needed to send, mark read or administer lifecycle. Two existing gRPC
serving threads, a plain unary guard and one admitted watch are sufficient; never
hold that unary guard across watch/network waits. B verifies an idle watch stays
open while an Owner mutation completes and its update reaches the watch.

A supplies native policy/query orchestration, post-commit notification sequencing,
compatible write locking and wire/IPC declarations. B supplies Alembic revision
backfill/sequence, journal mappings/query, Redis Pub/Sub, composition/protected
stream adapters and native/UI application/reconnect. Keep Node grants narrow.
Discovery already checks all retained Project identities; preserve inactive
registration/repository uniqueness and use existing lifecycle controls rather than
re-registering. Broader workspace transport migration remains MVP-11. The
[MVP-07 outline](https://github.com/craigholland/lighthouse/issues/89) defines actual
commit-order, lost-wake-up/reconnect and privacy evidence; fakes do not prove these.

### 7.10 MVP-08A operation and observation handoff

Complete the existing Node foundation; no process-management or observation
subsystem is added. Settings delegates operational ENABLED/SUSPENDED through the
protected Backend facade; Compose alone starts/stops containers. Initial mode
remains ENABLED. Readiness/dependency failure is independent of persisted intent;
an unavailable gRPC reply is never proof that the Node process stopped.

| Source | Consumed contract |
| --- | --- |
| `NodeAvailabilityService` | `set_mode(NodeAvailability, owner=...) -> NodeStatus` serializes with the existing authentication guard and commits desired mode/audit together; identical desired mode is a no-op. It never clears Sessions, reconciles implicitly or owns Docker. Existing get_status/reconcile retain their responsibilities. |
| `NodeRepository` | `get_configuration(for_update=True)` locks the Node-owned mode row; `save_mode(node_uid, mode) -> None` stages only that field in the shared transaction. Missing identity is RegistryNotFoundError; PersistenceError/unknown commit is preserved. Node composition injects its shared audit port. |
| Native observation | OperationalState is IDLE/BUSY/AWAITING_INPUT/UNKNOWN; ObservationSource is RUNTIME_REPORTED/HOST_OBSERVED. RuntimeObservation(runtime_uid, state, observed_datetime, source) is a latest immutable value with Node-stamped UTC receipt time, not an entity or host attestation. RuntimeObservationSnapshot relates it to the current Session slot without exposing bearer/digest. |
| `RuntimeParticipationService` | `report_observation(RuntimeObservationReport, token=...) -> RuntimeObservation` derives identity/time and requires the exact current Redis token at write. `observations(tuple[UUID, ...], owner=...) -> tuple[RuntimeOperationalView, ...]` rechecks local identities/current PG eligibility, then reads at most 100 Owner snapshots outside SQL. Missing identities are NOT_FOUND, not empty data. |
| `RuntimePresence` | `put_observation(token, observation) -> bool` atomically compares the existing current token slot; false is replaced/expired authority. `observation_snapshot(runtime_uid, eligible_credential_uid_or_None)` atomically reads latest value/current-slot relation. Retain the token digest internally only. ObservationUnavailableError is separate from Session/readiness failure. |
| Wire/native | Node administration adds SetMode/GetObservations; Runtime participation adds integration-only ReportObservation. Backend node_administration/v1 proxies GetStatus/SetMode/GetObservations through the existing verified service channel. Rust node_contracts and TS getNodeStatus/setNodeMode/getRuntimeObservations declare the next Settings/Owner consumers; B registers/wires them. No extra Agent tools are required. |

Healthy Node suspension preserves existing Sessions/heartbeats, authorized Message
acceptance, historical evidence and Owner inbox access, while refusing new Runtime
authentication and handoffs. The shared guard drains earlier authentication before
the mode changes. Already-admitted finite handoffs may finish. Enable does not
reset dependencies or fabricate readiness. Ordinary restart/recovery retains mode,
reconciles stale transient authority and requires fresh authentication as before.

An observation is current only for its exact current eligible Session and for
60 seconds after its Node receipt time. An old Session cannot overwrite newer
evidence or make a newly authenticated Session appear BUSY. Retain old source/time
diagnostically, but present effective UNKNOWN; missing data is also UNKNOWN.
Fresh repeated BUSY observations have no maximum work duration. Heartbeats do not
refresh observation time. Connection state, operational state and participation
remain independent; unverifiable connection is absent rather than falsely
DISCONNECTED. Observation-only failure must not stop otherwise valid messaging or
heartbeats, reset Sessions or trigger reconciliation. Reports are good-faith
integration declarations; platforms need not provide identical automatic support.
Within one current Session, the atomic put replaces evidence only for a strictly
newer Node timestamp at full native precision. Older/equal reports succeed without
replacing the latest value; false remains reserved for lost Session authority.
A new current Session's first report replaces prior-Session evidence regardless
of its timestamp. Report responses acknowledge the submitted report; Owner
snapshots supply latest effective state. Unavailable reads invent no source/time.

A supplies native policy/orchestration, compatible Node mode repository operations
and wire/IPC declarations. B grants the Node only desired_mode UPDATE and required
audit INSERT through Alembic, implements Session-bound latest Redis observations,
protected adapters/composition, supported host reporting and minimum Settings/Owner
display. Preserve narrow Backend/Node privileges and uncertain-commit metadata.
Transient presence refreshes through bounded snapshots; durable Message updates
retain the MVP-07 feed. No observation history table, capability verification,
automatic supervisor or separate diagnostics infrastructure is introduced. The
[MVP-08 outline](https://github.com/craigholland/lighthouse/issues/90) defines the
small actual pause/restart/dependency/observation demonstration and evidence limits.

### 7.11 MVP-09A Claude integration handoff

Consume accepted MVP-04–08 at integration `65ef619761465c01d1a27642caf9c14a143a0778`.
Select the official Python `claude-agent-sdk==0.2.190`, using its bundled Claude
Code process and a dedicated retained context. The optional host-only
[requirements-claude.lock](../../../requirements-claude.lock) reuses the existing
runtime closure and adds the SDK/sniffio; Node/Backend images gain no dependency.
Claude API authentication is separate from the Runtime's Lighthouse key/Session.
Use the Owner-provisioned protected API credential only in the integration process;
the Windows MVP uses its existing Owner-operated DPAPI provisioning. No key or
Session token enters prompts, tool arguments, history, logs or source control.

| Consumed source | Contract / responsibility |
| --- | --- |
| `infrastructure/adapters/claude_context.py` | `context_reference(session_uid) -> str` names an already verified actual SDK context as `claude:<UUID>`; `input_text(DeliveryOffer) -> str` preserves the immutable Message/correlation and omits offer_count; `retained_receipt(offer, session_uid, history) -> HostReceipt or None` supplies only exact positive user-input evidence. |
| `services/contracts/communications.py::RuntimeGateway.accept` and `infrastructure/adapters/runtime_delivery.py::deliver_to_host` | Reuse the existing native delivery contract without another Service/Protocol/Domain entity. The host boundary owns SDK I/O; no SQL scope spans it. |
| `infrastructure/adapters/runtime_node_client.py::RuntimeNodeClient` | Reuse authenticate, heartbeat, observation, take_next, acknowledgement/outgoing messaging and disconnect over verified Node TLS. Runtime identity survives fresh authentication. |
| `services/api/communication_tools.py::install_tools` | Register the same six role-safe MCP schemas/handlers on the official MCP Server, supplied through the SDK's supported in-process MCP configuration. Tool callbacks delegate to RuntimeNodeClient; no credentials are model arguments or CLI configuration strings. |

Establish and verify the actual retained SDK session before TakeNext. Preserve its
context reference for retry/restart; a new or missing context cannot resolve an
old handoff. Before any reoffer reaches Claude, check exact canonical user input
in that same context. Positive matches return DELIVERED without a new model turn;
assistant text, tool results and subagent messages do not count. The SDK history
reader can return no messages or skip malformed lines: absence never proves
non-acceptance. An uncertain reoffer without positive evidence stays uncertain,
without resubmitting input. Declare idempotent acceptance only when the adapter
implements this deterministic suppression, including ordinary restart. READ still
requires the explicit correlated MCP acknowledgement; a reply is a separate Message.
Claude consumes the Node-owned input disposition (see §7.23). Evidence-only
offers cannot start a query, even when retained history has no match.

Dot implements a manually started adapter with private explicit configuration,
SDK/context bootstrap and resume, protected credential loading, the gateway loop,
and programmatic 15-second heartbeats independent of SDK/model/tool waits. Polling
may wait for an idle context while pending work remains in PostgreSQL. Report only
supported operational events and label unavailable information UNKNOWN. The first
reference profile enables only the six Lighthouse tools by default. Optional
Claude host work is scoped separately in §7.25. No public API, schema, persistent entity, distributed
locking, plugin framework or additional infrastructure is required.

Bounded evidence already establishes a live authenticated two-turn context,
supported session/history lookup, and each of the six unchanged MCP tools called
once by Claude against synthetic RPC responses. These checks prove SDK/MCP
compatibility, not actual Node persistence, heartbeats, receipt authority or
collaboration. B demonstrates those with actual disposable PostgreSQL/Redis/TLS,
one small Codex exchange, and ordinary same-context restart/duplicate handling
under the [MVP-09 acceptance outline](https://github.com/craigholland/lighthouse/issues/91).
Claude Channels is not selected. Dot's selected boundary follows in 7.12;
full four-Runtime acceptance remains MVP-12.

### 7.12 MVP-10A Dot integration handoff

Consume accepted MVP-04–09 at integration `ad79caf9046c32b17c5947b1416c8aa2e7fbcb78`.
Select the official Python MCP SDK 2.3.0 with its supported event extension,
the existing Owner-approved Platform tunnel and private Lighthouse test plugin.
One manually started native adapter serves one registered Dot Runtime and one
approved existing chat. The optional [requirements-dot.lock](../../../requirements-dot.lock)
adds only `standardwebhooks==1.4.2`; Node/Backend images are unchanged. Do not
instantiate mcp-webhook-events, SQLite, another journal or a generic event framework.

| Consumed source | Contract / responsibility |
| --- | --- |
| `infrastructure/adapters/dot_context.py` | `context_reference(context_uid: UUID) -> str` names the private operator-bound chat; `delivery_event(offer: DeliveryOffer, context_uid: UUID) -> dict` emits `lighthouse.message_available`, original Message UID/time, full role-safe immutable Message and correlation (also used as the event ID). No offer count, other Runtime identity or internal assignment enters the payload. |
| `DotEvents.send_first` / `delivery_event` | Post only NEW_INPUT to the verified active subscription, with the correlation UID as the event ID and the original Message UID in the payload. EVIDENCE_ONLY never posts; declare `idempotent_acceptance=False`. A callback response is not recipient evidence or a HostReceipt. |
| `RuntimeNodeClient` / `install_tools` | Reuse Runtime key proof, verified Node TLS, fresh Session, independent 15-second heartbeat and six existing role-safe MCP operations. The adapter keeps signing key/Session custody; tools never receive credentials or Owner authority. |
| Official MCP Server | Host the six tools and `events/list`, `events/subscribe`, `events/unsubscribe` on the same private authenticated loopback endpoint. One selected context filter and one active verified subscription; a different destination must not silently replace it. No custom MCP transport. |

Keep Runtime UID, temporary Lighthouse Session, configured context UID and
subscription/callback identity distinct. The context UID is private configuration,
not proof of a provider conversation. Each start requires an explicitly authorized
fresh subscription from the intended existing chat before TakeNext. Verify the
signed callback challenge and subscription readiness; a new callback alone does
not prove the same chat. Grant at most ten minutes (and no longer than requested).
Keep callback URL/signing secret in memory, absent from logs, prompts and source;
unsubscribe before planned restart and re-subscribe afterward. Do not claim
subscription survival. Keep the local transport principal separate from Runtime
authentication and the provider tunnel key; reuse protected operator provisioning.

Use established Standard Webhooks signing and bounded HTTPS with current public
address validation, DNS pinning, TLS hostname verification and no redirects.
Do not log payloads, raw provider failures or secrets. A callback 2xx acknowledges
transport custody only. DELIVERED/READ require positive intended-context evidence;
the existing explicit correlated READ tool can establish both. Observations stay
UNKNOWN unless supported evidence exists; bridge heartbeat is not Dot activity.

Node journal policy prevents unsafe uncertain reoffers across restart. It does not
prevent two newly prepared replies to the same input. Retrying an outgoing
submission must preserve the exact prepared Message; do not prepare a new UID to
hide an uncertain result. No provider exactly-once guarantee is asserted. If two
consuming turns appear, stop that path and report the gap rather than add a cache.

The bounded A probe established six-tool/event discovery, signed callback
verification, one event reaching the intended chat, explicit READ and an exact
reply using synthetic RPCs. One repeated same-ID event produced no second observed
event turn/reply before unsubscribe; this is not deterministic provider proof.
B must demonstrate actual PostgreSQL/Redis/TLS authority and attribution, one
Owner–Dot exchange, a small Codex exchange and ordinary restart: same Runtime and
configured chat, fresh authentication/subscription, completed input not reoffered,
never-attempted pending input resumed and uncertain input held. Verify the new
subscription's chat through fresh input/correlated READ. Follow [#92](https://github.com/craigholland/lighthouse/issues/92)
and the three-attempt rule; no ordinary deployment or new tunnel/public ingress.
No new Domain entity, Service Protocol, database mapping, gRPC or IPC operation
is required. B supplies only the native adapter, bounded callback I/O, launcher
configuration and operating evidence against these existing contracts.

### 7.13 MVP-11A desktop migration handoff

Consume accepted MVP-01–10 at `5b42f69cdf32747218583828a3833537443aa375`.
Reuse existing native Domain values/errors, application-owned ports, PostgreSQL
repositories, CredentialStore and business Services. No new Domain entity,
Service, Protocol, schema, dependency or alternate execution path is required.

| Existing Service / versioned Backend package | RPCs → named IPC commands |
| --- | --- |
| ProjectService / `projects.v1` | ListProjects → `list_projects(state)`; GetProject → `get_project(projectUid)` |
| RepoAccountService / `repo_accounts.v1` | ListRepoAccounts → `list_repo_accounts`; GetRepoAccount → `get_repo_account(repoAccountUid)` |
| GithubAuthorizationService / `github_authorization.v1` | GetConfiguration → `get_github_configuration`; StartAuthorization → `start_github_authorization`; GetAuthorization → `get_github_authorization(attemptId)`; PollAuthorization → `poll_github_authorization(attemptId)`; CancelAuthorization → `cancel_github_authorization(attemptId)`; GetCandidates → `get_github_candidates(attemptId)`; RefreshCandidates → `refresh_github_candidates(attemptId)` |
| RepoAccountRegistrationService / `repo_account_registration.v1` | RegisterAccount → `register_repo_account(attemptId, candidateId, label)` |
| AccountAuthorizationService / `account_authorization.v1` | CheckAuthorization → `check_repo_account_authorization(repoAccountUid)` |
| RepositoryDiscoveryService / `repository_discovery.v1` | DiscoverRepositories → `discover_repositories(repoAccountUid)` |
| ProjectRegistrationService / `project_registration.v1` | RegisterProject → `register_project(input)` |

`backend/desktop/v1/desktop.proto` owns shared public projections, reusing the
existing participation wire ProjectState. Rust `desktop_contracts.rs` and
TypeScript `api/desktopContracts.ts` define the next actual consumer's values.
No arbitrary-RPC bridge is introduced. External IDs use positive signed-64-bit
wire integers, translated directly to/from canonical decimal strings in Rust/JS;
never pass through JS Number. Public configuration excludes browser CSRF, provider
credentials and native bearers. Attempt/candidate identities and current-provider
checks retain their existing semantics. Account type/state strings retain the
existing finite vocabulary; unsupported responses are invalid, not invented data.

`ProjectService.list(*, state: ProjectState | None = None)` returns a tuple of
ProjectModel in a short read-only scope. None means ALL; ACTIVE/INACTIVE explicitly
filter, and get(uid) returns either state or None. The repository contract and
default all-state behavior are unchanged. Wire omission means ALL; named IPC takes
ACTIVE/INACTIVE/ALL and the ordinary workspace explicitly defaults ACTIVE.
Reconciliation must request ALL and compare the exact repository ID. An INACTIVE
match is an existing Project to inspect/reactivate, never a new Save; failed reads
are not absence. Discovery's native RepositorySelection now includes project_state
beside project_uid, including inactive registrations. Legacy HTTP serialization
remains unchanged during staging. State changes refresh workspace projections;
inactive history remains navigable. Owner Message details show submission
attribution separately from delivery attempts, including replies with no attempt.

Reuse NativeClient's verified loopback TLS/CA/localhost and private bearer gate.
Only the authenticated native Backend boundary constructs OwnerAuthority; React
never obtains credentials. Ordinary metadata, attempt status and cancel use 20s;
other GitHub configuration/provider/discovery/registration calls use 75s on BOTH
the channel Endpoint and RPC Request, with the existing 5s connection bound.
NativeClient.connect_with_timeout/request_with_timeout implement the explicit
budget choice without changing current enrollment calls. Reject expired/cancelled
requests before admission. After admission, cancellation invalidates local display
or calls the existing explicit cancel operation; it cannot promise rollback or
interrupt provider I/O. Never automatically replay mutations.

B composes one process-owned GitHub workflow graph, retaining attempts/candidates/refresh
guards; each native call still creates its
own worker-local repositories/Sessions and Services retain transaction boundaries.
No SQL scope spans provider/credential-store/Node I/O. Do not hold the enrollment unary guard
across desktop provider calls: the existing Services own attempt/refresh admission,
and status/cancel must remain usable while a provider operation or conversation
watch waits. Use four native serving threads/eight admitted RPCs and nonblocking
admission for at most two concurrent slow desktop calls (the 75s category above).
Reject a third before credential probes, SQL or Service admission with
RESOURCE_EXHAUSTED, code=busy and outcome_unknown=false; never wait for a permit
on a serving thread. Release the permit in finally on every outcome. Short
metadata/status/cancel bypass this gate, preserving capacity alongside the single
conversation watch. No worker framework or additional Backend process. Bound desktop
requests to 4KiB and retain the existing bounded responses and sanitized failures.

Desktop RPC failures carry curated `lighthouse-code`, explicit
`lighthouse-outcome-unknown` true/false and optional bounded integer
`lighthouse-retry-after` trailing metadata. Map invalid input to INVALID_ARGUMENT,
missing records to NOT_FOUND, duplicate repository to ALREADY_EXISTS, rejected
current workflow/attempt state to FAILED_PRECONDITION, rejected native identity to
UNAUTHENTICATED, and unavailable provider/store/storage to UNAVAILABLE. Preserve
existing useful FlowError codes, provider rate-limit delay and PersistenceError's
uncertain outcome. Use `registration_uncertain` with unknown=true where applicable.
Rust returns only DesktopFailure(code, detail, outcome_unknown, retry_after), never
raw provider/status/exception details. Without an explicit classified server
outcome, transport UNAVAILABLE/DEADLINE_EXCEEDED/CANCELLED/UNKNOWN during a mutation
is uncertain; no response proves rollback. Definite pre-admission failures stay
definite. Reuse existing UI recovery owners; readback must not attribute a competing
registration to this request or automatically resubmit it.

A supplies these consumed wire/native definitions, compatible state query and
discovery projection, explicit native timeout methods and generated-contract
checks. A leaves the existing routes in place until the B cutover. B implements Backend
translation/composition, named Rust commands, React call-site/state changes and
the loopback Compose native listener/secrets/port configuration. Container bind may
be 0.0.0.0 internally with host publication restricted to 127.0.0.1; native remains
loopback. Preserve Node separation, private networks and Caddy's two health GETs.
Retire the 15 replaced metadata/GitHub/discovery/registration HTTP routes after
native replacement works; keep narrow health and actual ingress boundaries.
No retained desktop HTTP fallback or new webhook deployment is required.

The [MVP-11 outline](https://github.com/craigholland/lighthouse/issues/93) requires
actual Tauri-to-Compose native metadata and protected workflow evidence, exact
large IDs, inactive re-entry, a lost-result readback and responsive cancellation.
With two slow calls held and one idle watch, an excess slow call is refused
definitely and status/cancel still completes through the native boundary.
Synthetic GitHub/store fixtures establish wiring only; live authorization/Save
remain explicit Owner actions. B supplies the operational proof; wire compilation
and source contracts alone do not establish it.

### 7.14 MVP-12A assembled acceptance handoff

Finish MVP-11's actual native desktop migration before assembled acceptance.
Reuse the existing application/Compose, four manually started adapters and active
operator guides; no new Domain, Service, Protocol, schema or production RPC is
needed. `tools/check_mvp_collaboration.py::check_collaboration` consumes captured
OwnerJournalEntry and RuntimeOperationalView values from existing native RPCs.
Its participant map binds codex_a/dot/codex_b/claude to actual distinct Runtime,
ProjectRole, RoleAssignment and retained host-context identities. It checks one
Owner input, three Lead requests, three peer replies and one Lead report, exact
reply links, submission/recipient attribution, positive Runtime READ milestones,
durable Owner receipt and contemporaneous CONNECTED evidence for all four. No
extra Messages may be filtered out. Synthetic helper tests establish discrimination
only; B must capture real RPC responses while the four real processes operate.

The [existing pilot guide](mvp-04b-conversation-pilot.md#assembled-mvp-acceptance-mvp-12)
and [MVP-12 outline](https://github.com/craigholland/lighthouse/issues/94) define
the small collaboration, restart/independence, pause/Project lifecycle and separate
historical-restore demonstrations. Use fresh disposable data/volumes; never restore
or seed the ordinary Owner deployment. Reuse unchanged upstream proof and correct
demonstrated blockers in their owning capabilities. Record exact checked source,
actual host targets, process liveness, captured evidence and scoped cleanup. A
Linux container alone is not a native Linux host demonstration. Craig deferred
macOS host acceptance on 2026-12-07 and retained Linux/Ubuntu host acceptance;
record actual host execution and the Ubuntu/WSL environment limits. macOS remains
deferred and unverified. Craig retains final assembled acceptance. MVP-13 remains deferred.

### 7.15 AR-01A delivery confirmation handoff

Tranche 1 uses `codex/agent-registry-tranche-1`, based on
`agent_registry_hardening`; its A/B PRs remain subject to Craig's merge authority.
This additive contract is consumed by AR-01B (#170). It is not operational
delivery evidence until the Service, transport and adapter changes pass B.

- `RuntimeMessagingService.ConfirmDelivery` accepts only Message UID and original
  correlation UID and returns the current Envelope. The intended Service entry
  is `MessagingService.confirm_delivery(message_uid: UUID, correlation_uid: UUID,
  *, token: str) -> Envelope`; use native values, existing journal and short scope.
- Authenticate the current Session and revalidate current Runtime/key/participation
  in PostgreSQL. Match the exact Message, original attempted Runtime and recorded
  correlation; preserve its historical RoleAssignment even after closure. A new
  role occupant cannot confirm another Runtime's attempt. No new handoff or
  current ProjectRole authority is granted by historical confirmation.
- A previously admitted host handoff can establish DELIVERED without the role's
  `message.acknowledge` permission. It can never establish READ. Use observed Node
  UTC time and existing monotonic Envelope methods; repeated or late confirmation
  must preserve established timestamps and READ. Never create an attempt from a
  confirmation or infer host acceptance from an RPC/queue success.
- Keep `Acknowledge` and its wire fields compatible: both legacy DELIVERED and
  explicit READ still require the attempt's retained acknowledgement permission.
  The existing six Agent MCP tools remain unchanged; `lighthouse_acknowledge_read`
  submits READ. ConfirmDelivery is absent from their allowlist and input schemas.
  "Host-only" describes this integration boundary under the trusted MVP model;
  it introduces no new authentication protocol or provider-capability proof.
- Host adapters use ConfirmDelivery only after supported positive host evidence.
  A denied confirmation preserves the journal milestone and cannot crash the
  whole loop or cause input replay. Handle a denied Agent READ separately. An
  unknown confirmation outcome remains uncertain; retain the original attempt.

B must demonstrate the read/send/no-acknowledge case on actual Node/PostgreSQL,
wrong Runtime/correlation and revoked/stale Session refusal, fresh authenticated
historical confirmation after assignment closure, and late DELIVERED after READ.
Exercise rejected host confirmation and rejected Agent READ separately, including
subsequent otherwise valid operation without duplicate host input. Contract checks
establish only the additive wire shape and MCP exclusion; they do not prove B.
The no-replay check must pass beyond the original handoff's retry/backoff window,
including unavailable or nonmatching host history after positive host acceptance
and rejected confirmation; an empty poll during backoff is insufficient evidence.

Codex and Claude use the native host confirmation path. Only Node's new-input
disposition permits a new turn (see §7.23). An exact history match can establish
positive evidence; missing or unavailable history cannot authorize a new turn.
Dot has no positive host evidence from callback transport alone and keeps its
explicit READ path.

### 7.16 AR-04A bounded recovery handoff

AR-04B (#176) implements this contract; AR-08 consumes its single native retry
path. These are finite call budgets, not process supervision or automatic Node
reconciliation. Keep Runtime identity, verified working context, Session and Dot
subscription distinct.

- `PersistenceError.requires_reconciliation` defaults to true, independently of
  `outcome_unknown`. Unknown commit always requires reconciliation. Infrastructure
  alone may report false for recognized pre-commit statement failures (initially
  PostgreSQL lock timeout `55P03` and statement cancellation `57014`) after confirmed
  rollback and cleanup, with no invalidated/lost connection. Preserve this evidence
  across repository translation. Never infer it from exception text or successful
  rollback alone. Preflight/schema failures, dependency loss, unclassified errors,
  failed cleanup and commit uncertainty remain conservative; no SQL retry occurs.
  Transaction begin/setup (including SET TRANSACTION READ ONLY) is preflight,
  not an eligible application statement. Report the exception only after cleanup.
- Audit NodeWorkers._scope and NodeAvailabilityService._check/get_possession plus
  explicit invalidate paths. A proven statement-only failure fails its call without
  setting or clearing the existing reconciliation latch. A failed status probe still
  reports unavailable; it cannot claim readiness from incomplete evidence. Actual
  dependency loss continues to require explicit recovery, not a status GET reset.
- RuntimeNodeClient owns one bounded retry path: at most three attempts over
  thirty seconds total, with 0.25/0.75-second delays and per-RPC timeouts capped by
  the remaining monotonic budget, including backoff. Retry heartbeat and GetProjectContext/GetSentStatus/
  GetConversation only for UNAVAILABLE or DEADLINE_EXCEEDED. No backoff holds SQL
  scopes or blocks heartbeat/model progress. Other failures stop that operation.
  Native Codex stdio, Claude and Dot adapters consume this client. Direct Node
  MCP executes Node Services in-process and does not inherit native-client retry;
  do not duplicate the mechanism in the MCP server.
- SubmitMessage uses that same budget only for the exact original request: same
  UID and every immutable field, with no Prepare call or replacement identity.
  Retry selected transient transport failures or explicit unknown-outcome evidence;
  known admission/validation/authority/conflict rejections stop even if a status
  code also suggests retry. Revalidate authority normally on every Node request.
  A successful retry returns the authoritative existing Envelope. If any earlier
  attempt may have committed, later denial/exhaustion raises the native sanitized
  `SubmissionUncertainError`; all three tool adapters report outcome_unknown=true.
  Preserve the request for inspection/exact retry. Cancellation stops promptly,
  initiates no further attempt and cannot establish non-acceptance.
  For a Submit known to have rolled back before any acceptance commit, use the
  existing `lighthouse-outcome-unknown=false` trailer. An exact Submit may retry
  on transient transport failure with that trailer; missing metadata never proves
  rollback. A later refusal or rollback cannot clear earlier uncertainty. Only a
  matching immutable Message, recognized Envelope status and acceptance timestamp
  establish a successful Submit. A malformed success remains uncertain.
- TakeNext journals a claim. Retry the exact request on the same Session only
  after UNAVAILABLE with explicit, uncontested `lighthouse-claim-rolled-back=true`
  evidence from confirmed statement rollback and cleanup. Stop after the shared
  budget; never turn exhaustion into an empty queue. Lost or ambiguous claim
  responses stop that delivery loop with an unconfirmed reason; retain
  the original journal attempt and context for existing recovery/Owner review.
  Never replay host input from a transport error or missing history. Expired
  Sessions require explicit fresh authentication using the same verified context;
  revoked/suspended authority, unknown context or an expired Dot subscription
  cannot silently resume or create a replacement context/subscription.
- ConfirmDelivery can retry exact Message/correlation evidence on UNAVAILABLE or
  DEADLINE_EXCEEDED within the same budget. Only the receipt RPC repeats, never
  host work. Refusals stop; established DELIVERED/READ milestones remain monotonic.
  PostgreSQL authority reconciliation remains manual, and automatic reauthentication
  and process supervision are deferred (#237).

B proves a real PostgreSQL lock timeout creates no attempt, followed by successful
same-Session delivery after lock release without Node restart/reset. Separately
verify conservative dependency-loss/commit/cleanup cases, bounded read/heartbeat
recovery on the same Session while a host turn remains alive, current-key refusal,
unknown TakeNext and owned-child cancellation.
Drop an actual committed Submit reply: one invocation retries the exact request
and returns one PostgreSQL Message/Envelope; a later authority refusal retains
earlier uncertainty. No live-provider rerun is required for unchanged host APIs.

### 7.17 AR-02A LM Studio Runtime handoff

Craig released [AR-02 / #156](https://github.com/craigholland/lighthouse/issues/156)
as Tranche 3 after #206. A [#171](https://github.com/craigholland/lighthouse/issues/171)
consumes development `80a1a88acdfdc30f0a13b6f82355c6b54b4e387f`;
B [#172](https://github.com/craigholland/lighthouse/issues/172) consumes this exact
reviewed handoff on `codex/agent-registry-tranche-3`. Craig retains merge authority.
The older MVP-13 branch is preparation only; this handoff selects its successor.

**Selected mechanism and consumers.** One manually started
`infrastructure/adapters/lm_studio_runtime.py` entry point owns explicit local
configuration, model turn execution and composition. A private
`infrastructure/adapters/lm_studio_context.py` helper owns the continuation
checkpoint and input/receipt correlation. These are infrastructure concerns,
not new Domain entities or application Services. Reuse the following contracts:

The existing Agent Registry Runtime selector must offer `lm-studio` (LM Studio)
through the current native registration path; no new registration API or UI flow.

- Existing `RuntimeNodeClient` / `node_channel` for verified Node TLS,
  authentication, independent 15-second heartbeat, `take_next` and
  `confirm_delivery`; no new native API or wire surface.
- Official Python MCP SDK `stdio_client` / `ClientSession` against the unchanged
  `codex_stdio_bridge`, inheriting only the current Runtime Session outside model
  input. Discover exactly the six existing `communication_tools.install_tools`
  declarations; map them to LM Studio custom functions with the local Submit
  exception below. By default dispatch only the existing allowlisted MCP
  operations. Optional local work functions are scoped in §7.26. Return each
  function result with its original `call_id`. The shared MCP tools and Node
  contracts remain unchanged; no custom MCP endpoint or tool framework.
- Installed LM Studio `/v1/responses`, using existing HTTP dependencies, stored
  responses and `previous_response_id`. Continue a tool-result cycle until a
  completed stored response with no outstanding function calls; an HTTP success
  or intermediate response ID alone is insufficient. Bound request waits,
  per-turn tool calls and total turn duration. Do not automatically repeat an LM
  POST or execute a function call again after an ambiguous result.
- Existing native `DeliveryOffer`, `HostReceipt` and role-safe wire translation
  preserve the original Message UID/content, Project and correlation. Never put
  private keys, Session tokens, other Runtime identities or internal assignment
  attribution in the model input. Node retains all authority, journal and receipt
  ownership; no extra persistent application store or transport policy.

**LM-local prepared submission.** Replace only the model-facing Submit function
with `lighthouse_submit_prepared_message`, accepting exactly `message_uid`.
After a successful MCP Prepare, retain an isolated exact copy of its complete
Message in memory for the current turn and return the prepared candidate to the
model. Its existing `message.uid` is the reference; no additional identity is
introduced. An explicit model Submit resolves that reference and calls the
unchanged MCP `lighthouse_submit_message` with the complete retained Message under
the current authenticated Session. Node still validates current authority.
Keep confirmed candidates available for exact repeated submission within that
turn; preserve existing bounded exact-retry and uncertain-outcome stop behavior.
Unknown or expired references fail explicitly without dispatch, reconstruction
or replacement preparation. The cache is private to this Runtime's working
context and turn, discarded when the turn ends, and never checkpointed or shared
across Runtimes. Do not automatically send, repair recipient/reply fields, replay
after restart or alter explicit READ and final-response requirements. The model
must still supply the intended recipient and reply link during Prepare. Other
Runtime tool projections follow §7.24 without changing the canonical Node tools.

**Context and recovery.** Bind one private checkpoint to the exact Runtime,
model, stable host-context reference and current provider continuation. These
identifiers have distinct meanings; neither reauthentication nor a new response
ID creates a new Runtime or host context. Establish a completed bootstrap context
before the first claim. On ordinary restart, validate the saved continuation with
LM Studio before `TakeNext`; use one bounded no-tools resume under the same
in-flight/save discipline if no supported read-only lookup is available. Rejection
or ambiguity stops before claiming. Never silently replace an absent/invalid
provider continuation. Declare `idempotent_acceptance=false`.
Unsupported operational observations remain UNKNOWN; heartbeat is independent of
model work. A single OS-held writer lock on a stable sibling file protects each
checkpoint across processes; do not lock the checkpoint inode replaced by saving.

Atomically persist an in-flight marker before outward model input, including
bootstrap. For an offered Message retain its exact UID/correlation in that marker.
After the matching completed response, atomically save its new continuation and
clear the marker before host-only `ConfirmDelivery`. Earlier explicit model READ
or replies may already be journaled: preserve that evidence even if a later turn
or checkpoint write fails. A failed confirmation never permits another model turn.
In-flight/unknown checkpoints refuse new claims on restart; do not replay input,
tools or an older continuation. Explicit Owner recovery preserves the affected
checkpoint and Node history, reviews any existing receipts/replies, and may
deliberately initialize a new context; no automated reconciliation subsystem.
The checkpoint stores continuation/correlation only, not a second transcript or
delivery journal. Keep it and fixture credentials outside Git/logs; no LM Studio
MCP permission/configuration change is required by the selected route.

**Bounded evidence.** On the consumed source, a disposable Python 3.15.1 driver
with official MCP 2.3.0 and actual PostgreSQL 17/Redis authenticated a fixture
Runtime. Installed GPT-OSS 20B Q8_0 called real `lighthouse_prepare_message`,
received its matching `function_call_output`, and returned the Node-generated
Message UID absent from the prompt. A fresh HTTP client recalled that tool-only
value using the final continuation and new input, without transcript replay.
The owned MCP child, temporary trust and containers were cleaned up; the test
model was unloaded and LM server stopped. This proves the mechanism, not B's
complete integration. Native configured MCP remains a permission-dependent
alternative, not a required second implementation. No new model/dependency.
See [LM Studio's endpoint comparison](https://lmstudio.ai/docs/developer/rest)
and [Responses contract](https://lmstudio.ai/docs/developer/openai-compat/responses).

B demonstrates private Runtime/key/context setup and readiness; actual
Owner → local Runtime → Owner and ProjectRole peer exchanges with explicit
correlated READ, attributable replies and role privacy; ordinary adapter restart
with retained context; and interruption after outward submission but before
checkpoint completion, refusing further claims without replay/fork. Cover an
earlier READ/reply followed by checkpoint failure with a focused fake and check
that existing Node evidence survives. Exercise one installed model first; each
additional model and LM server-restart persistence need separate evidence before
support is claimed. Use a few meaningful boundary regressions, exact checked
source, existing owned fixtures and cleanup; no live-provider rerun, GUI campaign,
new dependency, model download or generic execution/recovery framework.

### 7.18 AR-07A bounded retained-input lookup

AR-07 (#161; A #181, B #182) selects the installed Codex App Server's supported
`thread/items/list` API for positive input lookup. A metadata-only `thread/read`
must first verify the exact retained thread. Metadata and at most four descending
pages of 16 items share one ten-second lookup budget. Follow only valid returned
cursors; repeated cursors or malformed pages make the lookup uncertain.
Retain the existing 16 MiB frame limit. Do not use full-history reads as a fallback,
including on resumed first offers, timeouts or oversized responses.

The existing Codex infrastructure adapter owns this change; no Domain value,
Service, Node API, checkpoint or history store is added. Match the original
canonical Lighthouse user input, Message UID and correlation in that verified
context. Finish the selected window before returning a match, including when
an earlier page matched; a conflicting later row overrides that match.
Wrong-context, malformed, unavailable or out-of-window evidence stays uncertain.
A positive lookup never starts a turn;
`clientUserMessageId` remains correlation, not a provider duplicate-suppression
guarantee. A clean completed or capped-window miss permits a genuine Node
new-input offer to submit once, including after resume; an invalid or unfinished
lookup does not. Evidence-only offers remain history-only (§7.23). A history miss
is not permission to resend.

This bounds fetched pages and local inspection, with the unchanged frame cap and
a finite lookup deadline. It does not guarantee a small individual item, constant
host-side work or globally complete history. The pinned Claude SDK 0.2.190 reads
and parses the full transcript before applying its `limit`/`offset`; that pagination
alone is not an underlying-I/O fix. Keep Claude's truthful existing history path
and this limitation; do not invent a second store or transcript parser.

A checked CLI 0.173.0-alpha.4.1 against the prior owned synthetic Codex context:
two-item pages returned 2/2/1 items, with the known Lighthouse input on page three,
without resume or a model turn. B must verify exact matching and conflict,
wrong-context, deadline, missing and outside-window behavior, including a long
fixture that would expose an accidental full-history fetch. Reuse unchanged
delivery/identity evidence and record actual paging separately from fake-host
sequencing checks.

Manual idle-context replacement is a separate operator escape hatch, described
in the [pilot guide](mvp-04b-conversation-pilot.md#manual-idle-context-replacement).
It neither resolves uncertain old attempts nor satisfies a bounded-lookup claim.

### 7.19 AR-05A opt-in software-task proof

AR-05 (#159; A #177, B #178) selects the existing Codex adapter for one harmless
software task in a standalone disposable repository with its own Git metadata.
The Node still accepts/routes Messages and retains receipts; it neither executes
commands nor gains a task scheduler, WorkAssignment entity or permission model.

Append `allow_workspace_write: bool = False` to the adapter's native Configuration
and expose `--allow-workspace-write` as an explicit operator option. Carry it
through the existing gateway to the launch, thread start/resume and turn-start
sandbox settings. When enabled, use the installed `workspace-write` /
`workspaceWrite` policy for the canonical selected standalone repository and its
real in-tree `.git` directory, network disabled and no extra temporary writable
roots. Before claiming work on start or resume, require the exact selected
`cwd` and an explicit grant for its `.git`. The returned list may include the
workspace or omit it when implicit in `cwd`; reject other roots or differing
restrictions. Launch and turn requests still specify both roots. The operator
grants the entire disposable Git directory, including config and hooks; this is
not a command-level allowlist. Linked worktrees and redirected Git metadata are
not supported. Keep the
current read-only behavior when omitted. On Windows, select the supported MXC
sandbox only for the adapter invocation and pass `SYSTEMROOT` explicitly to
shell children while leaving shell environment inheritance disabled. These
invocation-only overrides do not rewrite saved sandbox defaults or change the
sandbox policy; Unix launch is unchanged.
Use a small task-capable instruction variant only in that opt-in mode: the role
request may select work within the configured workspace, but cannot change host
permissions, inspect credentials, enable network, push or merge.

Keep `approval_policy=never`, the six explicit Lighthouse tool approvals and the
existing fail-closed handling of unexpected host requests. Do not automatically
approve shell/permission requests or use a sandbox bypass. Preserve the excluded
Session bearer and private host/key paths outside the workspace. No generic work
profile, command broker or new transport is required. A no-model App Server
`command/exec` preflight on the installed Windows CLI verified workspace write,
stage and local commit under `workspaceWrite` with network disabled; it is not
the requested Runtime demonstration.

B seeds a tiny standalone branch-label helper repository and fixed failing
unittest. One Lighthouse request asks the Runtime to implement
`normalize_branch_label`: lowercase whitespace-separated words joined by one
hyphen. Change only that source file, run the seeded check, and create one local
commit under the fixture Runtime identity. Explicit READ and the attributable,
linked reply containing the real SHA, changed file and check result are separate
from task success. Independently inspect the actual Git diff/commit and rerun the
check; model prose alone is insufficient. The read-only default must remain intact.

For bounded re-entry, retain the completed task context and deliberately leave
the result unconsumed by the Owner, verify idleness and the actual commit, stop
the adapter, then resume the same
Runtime/key/context. A new correlated request asks for the existing commit without
repeating edits or creating another commit. Compare HEAD, commit count and diff
to establish the same SHA and unchanged repository. This proves recovery of an
unobserved result after completed work,
not crash-safe execution in the middle of a command. Unknown outcomes remain
unknown; do not blindly rerun or introduce a task-recovery subsystem.

### 7.20 AR-06A Claude acceptance before task completion

AR-06 (#160; A #179, B #180) selects exact retained user-input evidence through
the pinned Claude Agent SDK, while the same SDK turn remains active. A bounded
SDK 0.2.190 / Haiku probe verified the canonical input in the established session
during one held fixture tool, before any terminal Result. READ and Node were
absent from that probe. It establishes the mechanism, not Node integration,
heartbeat overlap or long-task acceptance; those remain B evidence.

The existing Claude infrastructure gateway owns one active SDK turn and its
response consumer. For a NEW_INPUT offer, submit the unchanged input once and inspect
supported exact retained evidence off the event loop, within a finite early-evidence
window. Positive evidence may return the existing DELIVERED HostReceipt before
the terminal Result. Query return or a generic SDK event alone is insufficient.
Keep READ explicit and correlated. Evidence-only offers never start another turn
(§7.23); missing/conflicting/wrong-context evidence stays uncertain. Expiry
of the early-evidence window does not expire the task: retain its owner and allow
a final exact retained-input check at settlement before reporting unresolved
acceptance. Terminal-only evidence is never presented as early delivery.

The poll loop confirms that receipt through the existing Node interface, then
waits for its owned turn to settle before another claim. A denied or lost
ConfirmDelivery response does not release that active-turn slot. Continue independent
heartbeats and report BUSY while work remains active. A later turn failure,
timeout or cancellation cannot undo established delivery or READ. Retain the
original Runtime, Session, context and attempt attribution; do not detach a task
and present the Runtime as idle. On uncertain acceptance, preserve uncertainty
and ownership of any work that might still run rather than starting it again.

Append `task_timeout_seconds: float = 300.0` and `max_turns: int = 8` to the native
Claude Configuration, with matching operator options `--task-timeout-seconds`
and `--max-turns`. Require finite positive limits. Keep acceptance/history I/O,
connection and shutdown deadlines separate from the task execution limit and
the existing explicit SDK dollar budget. The synchronous bridge's finite wait must
accommodate terminal fallback; the old pilot wait must not abandon the owned turn.
No new worker, SDK dependency, host tool
permission or Node/RuntimeGateway contract is selected.

Cancellation and timeout remain the same turn owner's responsibility. Use the
supported SDK interruption/disconnect boundary and bounded cleanup, joining any
owned receiver before releasing its host context. At most one supported history
read may be outstanding: a timed-out off-loop read can still run. Retain its
ownership, do not enqueue overlapping scans, and discard late results after
cancellation rather than allowing them to publish a receipt. Caller deadlines
are not a claim of forcibly cancelling filesystem I/O. If quiescence cannot be
established, stop claiming; do not silently mark it reusable. Preserve known
milestones and report remaining uncertainty. The full-history cost of Claude's
supported lookup remains the AR-07 limitation, not a reason for custom parsing.

B verifies early DELIVERED while READ is still absent and the task is BUSY, a
real Node heartbeat renewal and no overlapping claim/turn. Hold READ until the
PostgreSQL journal shows DELIVERED while BUSY and a queued control input still has
zero attempts; confirm a heartbeat renewal before release. Use one controlled
SDK task beyond the former 75-second pilot limit within the approved aggregate
budget. Focused SDK fakes cover cancellation before/after acceptance and a later
failure retaining established milestones. Verify the actual consumer and safe
gate before the timed run; record costs, cleanup and unsupported cases honestly.

### 7.21 AR-09A persistent UUIDv7 generation

AR-09 (#163; A #185 / B #186) selects Python's standard `uuid.uuid7()` for
new persistent application identities. Native `UUID`, PostgreSQL UUID columns, canonical wire strings,
immutable `uid`/`<entity>_uid` references and permanent Project associations stay
unchanged. This is a generation convention, not a restriction on accepted UUID
versions or a source of authoritative event time.

| Existing owner | Generators selected for UUIDv7 |
| --- | --- |
| `services/repo_account_service.py` | New RepoAccount UID. |
| `services/repo_account_registration.py` | New AuthorizationBinding UID; reconnection retains the existing binding UID. |
| `services/project_service.py` | New Project UID and lifecycle audit UIDs. |
| `services/registry_service.py` | New Machine, Node, Agent, Runtime and administrative audit UIDs. |
| `services/runtime_credential_service.py` | RuntimeCredential record and credential-operation audit UIDs; never key material or download tokens. |
| `services/project_participation_service.py` | ProjectRole, RoleAssignment and administrative audit UIDs. |
| `services/lighthouse_node/availability_service.py` | Node-mode administrative audit UIDs. |
| `services/lighthouse_node/messaging_service.py` | Prepared Message UID, allocated once and retained unchanged through Submit/retry. |

Keep authentication challenge UIDs, delivery correlation UIDs, opaque protected
credential-store references and LM Studio local context handles on their current
generators. Their retention does not turn them into independent persistent
records. External/provider identifiers and supplied foreign references are not
reallocated. Direct Submit still accepts a complete valid Message without
Prepare, including an existing version-4 UID; conflicting immutable reuse is
rejected and an exact retry retains its original UID/value.

B reconciles the Lighthouse-owned identity standards/bindings, current V3
description, PostgreSQL guide and manual restore audit example. The retained V2.5
specification and `_archive/` stay unchanged. Update version-specific generator
assertions and selected fixtures; do not mechanically replace unrelated test
UUIDs. No Alembic revision, database UUID default/extension, ID service, UID
conversion or migration of Owner data is required. Dummy fixtures may be recreated
within their owned environment; existing records and references are not rewritten.

Acceptance uses the installed Python 3.15+ `uuid7` without a dependency change.
Exercise the selected Service creation paths, stable update/reconnect readback,
representative actual PostgreSQL identity/foreign-key persistence and canonical
wire round trips. Preserve a direct version-4 Message submission and exact retry
case. Continue ordering by accepted timestamps and commit-ordered journal
revisions, never UUID sort order or embedded UUID time. A inventories the owners
and verifies library availability; B supplies changed-generator and operational
evidence with disposable records. Existing provider acceptance need not be rerun.

### 7.22 AR-13A journal-driven delivery

AR-13 (#167; A #193 / B #194) selects removal of advisory Redis Stream hints.
This is an explicit OD-05/07 architecture amendment for Owner review, not a typo
fix or a Redis replacement. The current Stream UIDs are discarded before
PostgreSQL selects work; a different role can drain them without preventing the
intended role's claim. Hint calls add synchronous work without owning delivery.
B applies the following bounded source changes; A changes only the contract.

| Existing owner | Selected B change |
| --- | --- |
| `redis_message_hints.py`; `MessageQueue` | Remove the unused adapter and Protocol; no replacement queue or no-op facade. |
| `MessagingService` | Remove queue injection, recipient-occupancy lookup used only for hinting, and post-commit Stream offer. Preserve acceptance, exact duplicate handling, authority and conversation wake-ups. |
| `DeliveryService` | Remove queue injection/draining, hint-only `recover()` and queue-presence guard on Owner Retry. Keep persisted retry eligibility/request, FIFO claims, attribution, current Session/context checks and post-commit wake-ups. |
| `CommunicationsJournal`; PostgreSQL repository | Remove `pending_recovery`, whose only consumer reconstructs hints. Retain role-specific pending selection, the AR-03 index, journal lock/revisions and normal read/write scopes. |
| `NodeWorkers` | Remove queue composition and startup hint scan. Retain PostgreSQL/schema/identity checks, Redis presence reset, interface readiness and explicit manual dependency reconciliation. |
| Tests, errors and current guides | Remove only dead Stream fixtures/expectations/messages; reconcile active Stream/reconstruction instructions. Keep retained V2.5 and historical archive unchanged. |

No port, schema, dependency, persistence owner or Runtime/receipt API changes.
Retiring the code does not authorize deleting retained Redis keys; old unused
Stream keys may remain untouched. Redis loss still closes unverifiable Runtime
participation; authorized Owner PostgreSQL acceptance/history may remain usable.
No admission cache, automatic recovery loop or new worker is introduced.

A's owned PG17/Redis/TLS observation checks cross-role hint draining, durable
acceptance despite an injected Stream offer/read failure, and readiness/pending
work after explicit reconciliation with an injected reconstruction failure and
fresh authentication. This establishes the current advisory boundary, not live
Agent behavior or production performance. B demonstrates no Stream commands or
reconstruction, exact-UID retry, eligible FIFO, orphan assignment, held uncertainty
and a persisted safe Owner retry across restart/reauthentication. Reuse applicable
dependency-loss, presence and Pub/Sub catch-up checks. AR-14 separately measures
the actual before/after four-Runtime workload; fewer commands alone do not select
another production optimization.

### 7.23 Node-owned host-input disposition

`DeliveryOffer.disposition` distinguishes NEW_INPUT from EVIDENCE_ONLY. The
Node records the disposition in existing attempt metadata before handing it to
the adapter. Offer count still correlates negative reports and accounts for the
same bounded retry budget; it does not authorize host input. Neither disposition
nor offer count enters retained Agent input. Missing or unknown values are
EVIDENCE_ONLY, including on legacy attempt records.

The first claim authorizes NEW_INPUT. A subsequent NEW_INPUT follows only a
definitive NOT_ACCEPTED report on a known NEW_INPUT attempt and current
eligibility/backoff. Append a fresh correlation even for the same Runtime and
context, keeping the original Message and prior attribution. An eligible
uncertain recovery retains its original correlation and existing same-Runtime,
assignment, context and idempotency restrictions. Node rejects NOT_ACCEPTED on
EVIDENCE_ONLY, without changing uncertainty or enabling transfer. A history miss
or an Owner Retry does not create authority to send. Valid historical positive
receipts retain their Message-level effect and do not change newer attribution.

All four adapters honor the disposition. Codex and Claude may confirm exact
retained evidence without a new turn. Dot only posts authorized new input, with
the correlation as the stable event ID and the immutable Message UID in the
payload; callback custody is not a receipt. LM Studio does not dispatch
uncertain input it cannot recover. READ remains explicit and correlated.

### 7.24 Adapter-owned prepared Message references

Codex, Claude and Dot retain the existing six tool names. Their host projection
accepts exactly one of a complete `message` or the UID `message_uid` returned
by that host's successful Prepare. References submit the exact retained value
to the existing Node RPC; they carry no authority or delivery evidence. Node
MCP and stdio by default stay full-Message-only; Codex separately opts its
dedicated bridge in. LM Studio retains its already consumed reference alias
and canonical internal stdio client. Direct valid full-Message Submit and the
optional Prepare path remain unchanged.

The private helper limits a scope to 16 candidates, 256 KiB encoded data and
300 seconds from Prepare. Codex owns its dedicated bridge scope, Claude its
owned SDK turn (including after early acceptance), Dot its exact verified
subscription and Node Session, and LM Studio its model turn. Scope closure,
replacement and expiry invalidate references; late Prepare cannot populate a
replacement scope. Unknown references never submit or reprepare. Recheck the
captured scope just before dispatch, preserve earlier uncertain results across
exact retries, and never let a late completion change the replacement scope.

### 7.25 Opt-in Claude host work

The six Node communication tools remain the default and keep their existing
authority, receipt and prepared-Message rules. An operator may opt in on one
selected checkout with a private `--work-config`. The Claude SDK's
fail-closed PreToolUse hook scopes native Read/Edit to existing files in that
workspace. A separate host-only Check runs fixed operator argv and a finite
timeout without model-supplied arguments, a shell or inherited provider/Node
credentials. This is trusted-workspace scoping, not an OS sandbox or Node
execution API.

A verifiably settled turn-limit result is incomplete work, not a lost
context. Only later explicit new input may use that same healthy context.
An exhausted SDK client budget stops further work across Messages. Do not
reset it per Message or automatically start a replacement client. Explicit
operator resume requires the same verified context and a separately approved
remaining budget. Unknown or mismatched context, interruption and unsettled
work stay conservative. Do not replay work or undo already committed receipt
and reply evidence.

### 7.26 Opt-in LM Studio host work

Keep exactly the six Node communication tools and the existing prepared-Submit
projection in the messaging-only default. With an operator-selected workspace
and private work configuration, the adapter adds local Read, exact Edit and
fixed Check functions to the existing serial Responses loop. Read/Edit use
bounded UTF-8 files and scoped relative paths; Edit requires exactly one
occurrence of the old text. Check uses fixed executable arguments, no shell,
a timeout and bounded output, without inherited provider or Node credentials.
This is trusted local scoping, not an OS sandbox. No work function is a Node
tool or a role-authority grant.

Host work does not alter checkpoint or receipt semantics. A mutation may
already have taken effect when a turn stops. An in-flight checkpoint on the
same binding refuses re-entry before a claim, model request or work-tool
call. Preserve any changed artifact and committed journal evidence; do not
undo, replay or infer non-acceptance from the interruption.

## 8. Bounded MVP acceptance

Use the four named contexts in section 1. Register/manual-provision/authenticate each and assign distinct roles. Owner sends to Lead; Lead communicates with both Implementers and Architect; each returns an attributable reply; Lead reports to Owner. All four remain independently operating/authenticated during the demonstration.

Verify role-only addressing/current authority, retained history and honest supported PENDING/DELIVERED/READ evidence. Demonstrate ordinary restart, Backend-independent Node, operational pause/resume, approved Project inactivity/reactivation and straightforward recovery. Record actual platforms and unverified limits. AR-02 adds first-class local-model Runtime participation as a separate follow-up, without retroactively expanding this core four-Runtime acceptance.

Use small relevant checks and real functional evidence. Fakes, schema generation and container health cannot establish actual working-context delivery. No 100-Runtime load campaign, adversarial threat program, exhaustive type validation, cancellation or production-polish requirement.

Craig accepts the assembled result. Required unresolved capabilities remain visibly unresolved rather than marked passed. A Lead issue completes after required contracts/checks are approved and merged into the authorized base (the scoped integration branch for the Owner-released tranche); its Dot sibling then consumes those exact contracts subject to genuine upstream prerequisites.


## 9. Post-MVP expansion and deliberate exclusions

### 9.1 Lighthouse 2.0: multiple home-network Nodes

The future multi-Node architecture uses a centralized hub-and-spoke topology. All Nodes run the same underlying software; Central is an Owner-designated role of an existing Node, not a separate application. Each Node manages its locally associated Runtimes, RuntimeSessions, heartbeats, observations, and communications journal. Central maintains the future Node directory and Runtime-to-Node associations.

Non-Central Nodes communicate exclusively through Central and must never communicate directly with one another. All inter-Node Runtime communication passes through Central, including between Runtimes associated with different non-Central Nodes. Runtime-facing communication remains exclusively ProjectRole-based, independent of the location or identity of a role's occupant.

Each Node independently accepts and durably journals outgoing Messages; its acceptance receipt establishes custody by that Node. During Central outages, non-Central Nodes retain pending outgoing Messages locally until Central becomes available, then forward them through Central using the original immutable Messages and UIDs. Central unavailability never permits direct communication between non-Central Nodes.

All distributed implementation is post-MVP: remote registration/admission; inter-Node authentication/credentials; Central designation/replacement mechanisms; discovery/directory synchronization; inter-Node transport/routing protocols; distributed receipts/custody transfer; Central failure recovery/high availability; cross-Machine Runtime migration; and cloud provisioning/remote administration. Local persistence technology and distributed reconciliation also remain later design. Resolved OD-14 establishes these boundaries; it adds no distributed MVP functionality or dependencies.

### 9.2 Lighthouse 3.0: cloud and other network boundaries

Extend the same logical model to Owner-provisioned cloud VMs and other reachable Machines. Private addressing, VPN, DNS, TLS, firewalls, reconnect/backoff, remote administration, and costs need explicit decisions and actual deployment evidence. Installing inference software and models is separate from integrating a supported AgentRuntime.

Cloud provisioning, public exposure, multi-tenancy, cross-Owner federation, billing, and automatic Machine management are outside the MVP. A possible capacity goal of 100 Runtimes needs a later workload definition, resource budget, and measured validation.

### 9.3 Foundation worth preserving now

Use identities independent of Machine addresses and process lifetimes, explicit Runtime-to-Node association, clear app–Node and Node–Runtime contracts, serializable Message/receipt representations, and transport-independent domain policy. Keep Machine and Node conceptually distinct while implementing only their needed local behavior.

These boundaries support later expansion without requiring a distributed registry, remote trust system, routing service, broker cluster, or generic plugin framework in the MVP. Full Machine certificate lifecycle, cross-Machine Runtime migration, rich capability manifests, structured WorkAssignments, scheduling, automatic role allocation, model invocation, Agent launching, and advanced autonomy guardrails remain future work.

### 9.4 Future Project scope and integrations

Resolved OD-15 preserves the existing Release 0.2.0 Project contract for MVP: permanent GitHub repository and Repo Account association, with existing identity and association behavior unchanged. Agent Registry and communication concepts remain independent of GitHub-specific implementation details.

General-purpose nonrepository Projects are a legitimate future extension for collaborative research, creative work, business planning, and general multi-Agent problem solving. Revisit them only when an actual product requirement warrants it; no additional Project types/subclasses or speculative provider/repository association frameworks are required now.

Potential future integrations include GitLab and Bitbucket for source control/development, and Google Drive and Confluence for knowledge/content. They may supplement a Project's repository with documentation, specifications, research, and other information sources. These are possibilities, not MVP requirements or implementation commitments; do not introduce speculative integration frameworks or generalized content abstractions.

## 10. Decision index

Sections 1–9 contain the approved architectural details; this index records status and their locations only. OD-01 remains partially resolved; OD-02 through OD-15 are resolved at the architectural level. Bounded implementation details and post-MVP work remain deferred as specified in those sections.

### OD-01 — Initial Runtime integrations [MVP; partially resolved]

**Partially resolved:** Platform selection and architectural direction are established; technical feasibility and mechanism selection remain **Open Decision**. See [3.3 Agent host integration](#33-agent-host-integration), including the unselected Dot alternatives.

### OD-02 — Resolved: app–Node contract and state ownership [MVP architecture]

See [3.2 Lighthouse Node](#32-lighthouse-node), [3.4 State ownership](#34-state-ownership), and [7 Application architecture and persistence](#7-application-architecture-and-persistence).

### OD-03 — Resolved: Owner authority and local recovery [MVP]

See [6.1 Proportionate local trust](#61-proportionate-local-trust) and [6.5 Ordinary restart versus historical restoration](#65-ordinary-restart-versus-historical-restoration).

### OD-04 — Resolved: Runtime enrollment, authentication, and Sessions [MVP architecture]

See [5.1 RuntimeSession lifecycle](#51-runtimesession-lifecycle) and [6.4 Administrative audit and protected information](#64-administrative-audit-and-protected-information).

### OD-05 — Resolved: MCP and Runtime-facing transport [MVP architecture]

See [4.4 Runtime-facing interfaces and messaging infrastructure](#44-runtime-facing-interfaces-and-messaging-infrastructure), [5.3 Local journal and recovery](#53-local-journal-and-recovery), [7.1 Node packaging and lifecycle](#71-node-packaging-and-lifecycle), and the [AR-13 amendment](#722-ar-13a-journal-driven-delivery).

### OD-06 — Resolved: Message envelope and addressing [MVP architecture]

See [4.3 Addressing and attribution](#43-addressing-and-attribution) and [4.5 Message and Envelope domain models](#45-message-and-envelope-domain-models).

### OD-07 — Resolved: delivery queue and journal persistence [MVP architecture]

See [4.1 Minimum message flow](#41-minimum-message-flow), [5.3 Local journal and recovery](#53-local-journal-and-recovery), and the [AR-13 amendment](#722-ar-13a-journal-driven-delivery).

### OD-08 — Resolved: Runtime receipt evidence and sender notification [MVP architecture]

See [4.2 Receipt milestones, evidence, and notifications](#42-receipt-milestones-evidence-and-notifications) and [4.5 Message and Envelope domain models](#45-message-and-envelope-domain-models).

### OD-09 — Resolved: delivery failure and concurrency policy [MVP architecture]

See [4.3 Addressing and attribution](#43-addressing-and-attribution) and [4.6 Delivery ordering, retries, and cancellation](#46-delivery-ordering-retries-and-cancellation).

### OD-10 — Resolved: presence, observation, and participation [MVP architecture]

See [5.1 RuntimeSession lifecycle](#51-runtimesession-lifecycle) and [5.2 Connection, operational state, and participation](#52-connection-operational-state-and-participation).

### OD-11 — Resolved: role cardinality, Permissions, and lifecycle [MVP architecture]

See [2 Domain vocabulary and relationships](#2-domain-vocabulary-and-relationships) and [6.2 Role cardinality, Permissions, and lifecycle](#62-role-cardinality-permissions-and-lifecycle).

### OD-12 — Resolved: Node packaging and lifecycle [MVP architecture]

See [3.2 Lighthouse Node](#32-lighthouse-node) and [7.1 Node packaging and lifecycle](#71-node-packaging-and-lifecycle).

### OD-13 — Resolved: retention, audit, and restore procedure [MVP architecture]

See [6.4 Administrative audit and protected information](#64-administrative-audit-and-protected-information), [6.5 Ordinary restart versus historical restoration](#65-ordinary-restart-versus-historical-restoration), and [6.6 Retention and transient operational information](#66-retention-and-transient-operational-information).

### OD-14 — Resolved: multi-Node admission and Central operation [Post-MVP architecture]

See [1.2 Post-MVP direction](#12-post-mvp-direction) and [9.1 Lighthouse 2.0: multiple home-network Nodes](#91-lighthouse-20-multiple-home-network-nodes).

### OD-15 — Resolved: Project scope beyond repositories [MVP boundary; post-MVP extension]

See [7 Application architecture and persistence](#7-application-architecture-and-persistence) and [9.4 Future Project scope and integrations](#94-future-project-scope-and-integrations).

## 11. Review and readiness

Review the local functional workflow, clear ownership and real integration evidence. Contracts are established incrementally by Codex, approved/merged by Craig and consumed by Dot. Temporary prototypes authorized for MVP-01A are explicitly marked and not runtime acceptance. Outstanding OD-01 mechanisms require bounded evidence, not a global future architecture phase. Keep the three-attempt stop rule and report unresolved gaps.

The paired Issues under #82 govern the handoff. For MVP-01 through MVP-03, the Owner authorized `agent_registry_development` as the integration base: Codex may merge A contracts under advance approval and Dot's B PRs after independent review. This does not authorize promotion to development/main or later MVP work. Release each sibling against exact merged contracts and report remaining implementation/evidence gaps. No production cutover or external account setup is implied.

On December 6, 2026 (Pacific), Craig extended that arrangement to MVP-04/05 (#102–#105), using #82's capability acceptance outlines. On December 7 he extended it through MVP-12 on the same integration branch. Craig retains final assembled and ordinary Owner deployment acceptance; MVP-13 and development/main promotion remain unreleased.

## 12. Preservation map from 2.5

The unchanged [2.5 document](agent-registry-identity-spec.md) remains the detailed source reference. This table accounts for all 28 of its major sections. “Retain” preserves a principle, not every old algorithm or class. “Simplify” keeps the outcome while reopening mechanism. “Defer” moves implementation to post-MVP. “Reconsider” identifies a substantive change requiring explicit review. Old numeric budgets, proof machinery, and pass/gate sequences are not automatically binding on this new architecture.

| 2.5 section | Disposition | 3.0 treatment |
| --- | --- | --- |
| 1. Executive Summary | Retain; simplify | Section 1 makes actual local collaboration the purpose, with one Machine/Node and the four-Runtime reference scenario. |
| 2. Application Ownership and Authority | Retain authority separation; simplify trust | Section 6.1 and resolved OD-03 presume the local desktop operator is Owner, without independent Owner authentication. Stronger administrative security is post-MVP. |
| 3. Identity Architecture | Retain; reconsider topology | Sections 2–3 keep separate Agent/Runtime/Session/Machine identities and an autonomous background component, now one Node for the local MVP. |
| 4. Identity and Authority Relationships | Retain; extend vocabulary | Sections 2–3 distinguish Node from Machine and policy from transport, without prescribing a table for every noun. |
| 5. Owner-Controlled Registration and Enrollment | Retain; simplify | Section 5.1 and resolved OD-04 require explicit Owner registration, per-Runtime keys, and secure provisioning under OD-03's local trust assumption. Provisioning details remain technical design. |
| 6. Runtime Cryptographic Identity | Retain outcomes; simplify mechanism | Sections 5.1 and 6.1 separate identity/credentials and use key-possession authentication followed by Session reuse. Resolved OD-04 excludes the elaborate 2.5 proof machinery and custom cryptography. |
| 7. Machine Trust and Certificate Architecture | Defer remote lifecycle; retain boundaries | Sections 6.1 and 9 keep Machine transport trust distinct from Agent authority. Existing Caddy limits remain; remote Node/Machine trust is OD-14. |
| 8. Runtime Migration and Key Rotation | Defer migration; simplify replacement | Resolved OD-04 uses explicit revocation/replacement, invalidates old credentials/Sessions, and requires fresh authentication. Cross-Machine identity migration belongs to section 9 and OD-14. |
| 9. Capability Architecture | Retain distinctions; defer richer system | Section 6.3 keeps capability/evidence/permission distinctions and actual integration evidence. Versioned manifests and acceptance machinery are later work. |
| 10. Runtime Presence and Session Management | Retain; simplify | Section 5 and resolved OD-10 define 15/60-second heartbeat timing, independent connection/operational/participation states, simple shutdown, and honest observation. No elaborate 2.5 presence verification is inherited. |
| 11. ProjectRole Assignment Architecture | Retain; resolve constraints | Sections 2 and 6.2 keep assignment history distinct from work. Resolved OD-11 fixes global cardinality, configurable role Permissions, occupancy preservation, and atomic replacement without cascades. |
| 12. Agent, Runtime and Machine Lifecycle | Retain outcomes; stage breadth | Resolved OD-10 defines suspension/reactivation independently of observation; OD-11 defines occupancy and permanent Runtime retirement. Full Machine administration remains deferred. |
| 13. Application-Level Audit Architecture | Retain; narrow scope | Section 6.4 and resolved OD-13 retain minimal consequential administrative audits indefinitely, atomically where applicable, without duplicating retained records or permanently auditing routine events. Protected credentials are excluded. |
| 14. Backup Restoration and Authorization Recovery | Retain outcome; resolve manual procedure | Section 6.5 and resolved OD-13 use PostgreSQL/manual credential recovery, invalidate restored Runtime credentials/Sessions, provision fresh authorized keys, and hold restored pending Messages for Owner review. No elaborate recovery infrastructure. |
| 15. Domain Architecture and Craig Architecture Placement | Retain; resolve entry point | Sections 2 and 7 preserve native domain types, contracts, injection, and shared layers. Later Owner direction retains `lighthouse_node/__main__.py` in an independent container, with separate composition and Sessions. |
| 16. Application Service Responsibilities | Retain cohesion; simplify inventory | Sections 3 and 7 assign behavior before services/packages. OD-02 separates administrative/operational state; OD-12 shares applicable implementations without duplicating layers or process-owned resources. |
| 17. Role-Scoped Authorization and Concurrency | Retain; simplify enforcement | Sections 4.3/4.6, 6.2, and 7 require current assignment, Project/Permission/resource checks, and ordinary transactional constraints. OD-09 defines delivery concurrency; OD-11 resolves cardinality and atomic replacement. |
| 18. PostgreSQL Persistence Architecture | Retain persistent authority; extend infrastructure | Sections 3.4 and 7 preserve PostgreSQL 17, UUIDs, Alembic, repositories, and transactions. OD-07 retains commit-first PostgreSQL custody and journal-driven delivery; AR-13 retires Stream hints while preserving Redis presence/Pub/Sub. |
| 19. Backup Restoration and Authority Reconciliation | Retain; consolidate | Section 6.5/OD-13 distinguish ordinary restart from historical recovery. Restored records alone cannot restore authority; manual key replacement and Message review replace automated reconciliation/detection. |
| 20. Interaction with the Future Communication Core | Reconsider scope | Section 4 brings role-addressed messaging, Message/Envelope values, local PENDING/DELIVERED/READ milestones, and hybrid status notification/querying into MVP. Runtime attribution stays internal; structured WorkAssignments and scheduling remain post-MVP. |
| 21. Bounded Autonomy and Operational Guardrails | Retain authority limits; defer advanced coordination | Sections 3.3 and 6 prevent messages/capabilities granting authority. Section 9 defers autonomous orchestration and Agent launching. |
| 22. Operational and Frontend Requirements | Retain; simplify | Sections 1, 4, 5, and 8 require local conversations, roles, honest state, real-time status where available, and Owner viewing evidence for `READ`. Distributed inventory/control is future work. |
| 23. Explicit Scope Boundaries | Reconsider staging; resolve Project scope | Sections 1, 7, and 9 preserve Release 0.2.0's repository-backed MVP Projects and separate future topology, general-purpose Projects, and optional integrations under resolved OD-14/OD-15. |
| 24. Testing and Acceptance Requirements | Retain evidence discipline; replace scope | Section 8 requires actual selected-host communication and ordinary failure/recovery evidence. Historical results and large-load gates are not new proof. |
| 25. Implementation Planning Requirements | Retain readiness discipline; simplify | Section 11 requires bounded choices and acceptance criteria before implementation planning. This draft is not an implementation handoff. |
| 26. Deferred Technical Parameters | Distinguish decisions from deferred design | Sections 1–9 contain authoritative architecture; Section 10 indexes Open Decisions and references those locations. OD-01 remains partially resolved; bounded technical design and post-MVP implementation remain deferred. |
| 27. Final Architectural Model | Reconsider topology; retain separation | Sections 2–3 define one local Node inherently fulfilling Central responsibilities; section 9/resolved OD-14 extend the same software to Owner-designated Central and other Nodes later, without peer-to-peer bypass. |
| 28. Final Architectural Statement | Retain principles; expand immediate purpose | Identity, trust, authority, and recovery support the concrete MVP purpose: attributable bidirectional collaboration among a small role-assigned team. |
