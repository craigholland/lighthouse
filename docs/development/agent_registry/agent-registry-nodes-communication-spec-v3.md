# Lighthouse — Agent Registry, Nodes, and Communication Specification

**Specification version:** 3.0 — Draft 1

**Status:** Open for external architectural review; not implementation-ready

**Date:** 2026-12-04

**Project Owner:** Craig

**Architecture authority:** Craig Architecture

This is a fresh architectural draft for a small, useful Lighthouse MVP. It preserves important identity, authority, lifecycle, and recovery principles from [specification 2.5](agent-registry-identity-spec.md), which remains unchanged as a reference. The preservation map in [section 12](#12-preservation-map-from-25) explains the disposition of every major 2.5 section.

Specification **3.0** is this document's version. **Lighthouse 2.0** and **Lighthouse 3.0** below describe future product stages, not versions of this specification. None of those stage names is a delivery commitment.

Statements under MVP describe the intended outcome for review, not existing functionality. Items explicitly marked **Open Decision** remain unresolved. A candidate, example, or carried-forward proposal is not a selected implementation. Publishing or merging this draft does not authorize implementation, dependency installation, schema changes, Agent execution, or deployment changes.

## 1. Purpose and scope

Lighthouse enables one human Owner to bring independently operated Agent Runtimes together around a shared Project objective. Runtimes participate through assigned ProjectRoles, exchanging messages between roles and the distinct Owner participant in an understandable conversation through the Lighthouse UI.

The MVP is **one Owner, one Machine, one Lighthouse Node, and 3–4 Agent Runtimes**. The Node is an independently operated background process that serves as the communications switchboard for all participating Runtimes on that Machine. It remains separate from the main Lighthouse backend and frontend.

### 1.1 MVP outcomes

- The Owner can identify participating Agents and Runtimes, establish their permitted participation, and assign ProjectRoles explicitly.
- The Owner and ProjectRoles can send, receive, and reply to attributable messages through the Node. Runtimes participate through their assigned roles toward the same Project objective.
- The UI shows conversation history, delivery receipts, role assignments, and honest connectivity and observation information.
- The Node owns RuntimeSession management, heartbeats, Agent host observation, and the communications journal and delivery recovery.
- Disconnects, busy Runtimes, restarts, and uncertain acknowledgements have visible delivery states and finite operation waits. Pending Messages have no automatic MVP expiry.
- Identity, authorization, audit, and recovery safeguards remain proportionate to a trusted, single-user local deployment.

Basic bidirectional messaging is therefore **MVP scope**. Specification 2.5 deferred a future Communication Core; this draft deliberately brings the minimum useful communication path forward. Automated work allocation and a general orchestration framework remain post-MVP.

### 1.2 Post-MVP direction

| Product stage | Intended topology | Deferred work |
| --- | --- | --- |
| MVP | One Machine, one Node, 3–4 Runtimes | The single Node inherently fulfills Central responsibilities; no explicit designation mechanism or distributed Node directory is needed. |
| Lighthouse 2.0 | Multiple home-network Machines, each running the same Node software | Owner designates an existing Node as Central; admit Nodes, maintain their directory, and route Runtime communications through Central. All distributed implementation is post-MVP. |
| Lighthouse 3.0 | Extend that topology to Owner-provisioned cloud VMs and other network boundaries, including VPN-connected Machines | Remote trust, reachability, secure administration, disconnection handling, and operating costs. |

Approximately 100 concurrent Runtimes is a possible later capacity target. It is neither an MVP acceptance requirement nor a verified capacity or registration limit.

## 2. Domain vocabulary and relationships

These nouns name distinct responsibilities and identities. They do not each require a database table, service, package, or public API.

| Term | Meaning |
| --- | --- |
| Owner | The single human who controls participation, ProjectRoles, and consequential administrative changes. Owner authority is separate from Agent, Runtime, and Machine identity. |
| Project | The shared objective and context for collaboration. MVP preserves Release 0.2.0's permanent GitHub repository/Repo Account association. Resolved OD-15 defers general-purpose nonrepository Projects to a future product requirement. |
| ProjectRole | A configurable Project-scoped domain entity defining role identity, responsibilities, and Permissions, independent of its occupant; not a specialized Python subclass for a named role. |
| Agent | A logical participant, such as Codex or Dot, independent of a provider account, model, Machine, or particular working context. |
| AgentRuntime, or Runtime | One independently participating Agent working context with its own persistent identity. A reconnect does not itself create another Runtime. |
| Machine | The host on which software runs. It remains distinct from the Node installed there, even when their MVP relationship is one-to-one. |
| Node | The independently operated Lighthouse communications component serving locally associated Runtimes. Central is an Owner-designated role of an existing Node running the same software; the single MVP Node inherently fulfills Central responsibilities. |
| RuntimeSession | Temporary authenticated participation managed through Redis. It is distinct from persistent Runtime identity, an Agent host conversation, an MCP session, and a SQLAlchemy Session. |
| RoleAssignment | The Runtime-to-ProjectRole relationship, with assignment/release timestamps and preserved history. It establishes occupancy, not a separate Permission grant or unit of work. |
| Permission | A discrete supported Lighthouse operation from a predefined code catalog. ProjectRoles select Permissions; they do not belong to Agents, Runtimes, or RoleAssignments. |
| Message | An immutable Project communication with Owner or ProjectRole sender/recipient references, text content, a stable UID, and optional reply correlation. |
| Envelope | Mutable delivery state around one fixed Message. The Message UID identifies the communication throughout delivery; the Envelope has no independent UUID. |
| DeliveryReceipt | A lightweight value reporting a communication milestone, correlated by Message UID and reflected in Envelope attributes. No separate persistent Receipt entity is introduced. |
| WorkAssignment | A future structured unit of work. The MVP can discuss work in messages without implementing a task scheduler or execution engine. |

An Agent may have multiple independently operating Runtimes. A Runtime occupies at most one ProjectRole across the installation at a time; a role has at most one Runtime occupant and may be unoccupied. Machine/Node associations do not define permanent Runtime identity; Machine migration is post-MVP. A RuntimeSession belongs to one Runtime and conveys limited, revocable authority, evaluated against current RoleAssignment and ProjectRole Permissions for Project operations.

Persistent entity identities follow the existing application-generated immutable `uid: UUID` convention, using UUIDv4 and `<entity>_uid` foreign keys. Names, IP addresses, process IDs, model names, provider IDs, and credentials are not substitutes for those identities. Resolved OD-06 defines Message and Envelope in section 4.5; the Envelope is not an independently identified entity. Participant reference representation and persistence mappings remain bounded design.

### 2.1 Principal verbs

- **Owner:** register, enroll, assign, inspect, send, suspend, reactivate, retire, and explicitly recover participation.
- **Runtime:** connect, authenticate, report supported observations, send, receive, and reply within its current authority.
- **Node:** accept, journal, route, deliver, acknowledge, manage RuntimeSessions, collect heartbeats, and report observations and failures.
- **Main app:** manage administrative state and present the Owner's workspace, conversations, and operational state.

Neither a capability claim nor a message from another Runtime grants new permissions. Runtimes do not appoint themselves to roles or approve administrative changes.

## 3. Component responsibilities and boundaries

### 3.1 Main Lighthouse app

The Backend owns administrative state: Owner administration and authority, Agent and Runtime registration, Projects and ProjectRoles, RoleAssignments and permissions, and administrative lifecycle changes. The frontend provides the Owner's workspace: participating Runtimes and roles, conversations, receipts, connectivity, and explicit administrative actions.

The existing app remains a single backend process/worker with a loopback UI/API. Adding the separate Node is an intended MVP architecture change that needs its own approved implementation. It does not authorize extra backend workers, remote UI access, or new host listeners now.

### 3.2 Lighthouse Node

The Node serves all participating local Runtimes as one background process. It is authoritative for operational and communication state: RuntimeSession management, heartbeats, Agent host observation, Message acceptance/routing/delivery, receipts, and the communications journal and delivery recovery. Its state is not a secondary copy maintained by the Backend. The main app must not need one Connector process per Runtime. This single MVP Node inherently fulfills Central responsibilities without an explicit designation mechanism or distributed functionality.

The Node is independently startable and stoppable. It facilitates communication among already authorized Runtimes without the Backend or frontend, using current persisted administrative authority; administrative changes remain Backend-owned. Redis outages do not stop validated Message acceptance and PostgreSQL journaling, but delivery waits for Redis to return. PostgreSQL unavailability prevents new acceptance and successful durable acceptance receipts. The Node must not infer permission when current authority cannot be established; lost transient Sessions require fresh authentication.

The Node does not own an Agent's reasoning loop, approvals, context management, or model execution. It must use a supported integration to feed incoming communication into the intended Runtime. It does not gain authority to launch arbitrary Agent actions merely because it is a background process.

### 3.3 Agent host integration

An Agent host is the application or environment operating a Runtime. The initial integrations must demonstrate both outgoing communication and an actual incoming path to the correct Agent working context. A model loaded into LM Studio or another inference server does not by itself establish such a participant.

Small, cohesive platform-specific adapters may translate the common, provider-independent Node interface to a host's supported integration mechanism where necessary. They do not turn the Node into a process-per-Runtime topology. OD-01 records the selected platforms; technical feasibility and mechanism selection remain pending.

### 3.4 State ownership

| Concern | Authoritative owner | Boundary |
| --- | --- | --- |
| Administrative state | Backend | Owns registration, Owner authority, Projects/roles, assignments, role-Permission selections, and lifecycle writes. Lighthouse defines supported Permissions in code; Node reads current administrative state to enforce applicable communication authority. |
| RuntimeSession and heartbeats | Node | Manages transient Sessions through Redis and retains current connectivity, not heartbeat history. OD-10 sets 15-second heartbeats and 60-second expiry; permanent identity/administrative authority remains PostgreSQL-owned. |
| Messages, receipts, and communications journal | Node | Owns acceptance, routing, delivery/consumption status, receipt history, and recovery. Custody, receipts, ordering, retries, and cancellation are resolved in OD-07 through OD-09; exact technical parameters remain bounded design. |
| Agent host observation | Node | Accepts good-faith Runtime reports and supported automatic observations with timestamps/source. Resolved OD-10 keeps operational state independent of connection and administrative participation. |
| Agent execution | Agent host | Retains its normal execution and approval behavior. Integration mechanisms remain OD-01; delivery/consumption evidence follows resolved OD-08. |

Both Backend and Node directly access the existing PostgreSQL database using the established persistence architecture. Each process maintains its own database Sessions and transaction scopes, and each component writes only the state it owns. PostgreSQL retains persistent application authority; OD-05 additionally approves Redis for messaging and transient operational responsibilities. Do not duplicate authoritative persistent state or introduce a state synchronization framework. Preserve Craig Architecture conventions and Alembic-managed schema evolution.

OD-02 resolves these architectural boundaries. Exact API contracts, schemas, transaction implementations, and transport mechanisms belong to subsequent design and implementation.

## 4. MVP communication contract

### 4.1 Minimum message flow

1. The Owner submits to a ProjectRole, or an authorized ProjectRole submits to the Owner or a ProjectRole, in one Project. The Node validates the Message and current sender authority, including the sending Runtime's authenticated Session and role permissions; the desktop operator is presumed Owner under OD-03.
2. The Node durably persists the immutable Message, mutable Envelope, and pending delivery responsibility in PostgreSQL. An unoccupied recipient ProjectRole is a valid destination.
3. After successful commit, the Node issues the **NODE_ACCEPTED** receipt.
4. Eligible pending Message UIDs are queued in Redis Streams, without copying complete persistent Message/Envelope records. Unoccupied roles remain pending in PostgreSQL until delivery becomes possible.
5. The Node retrieves the authoritative Message from PostgreSQL, resolves the current recipient RoleAssignment internally, and checks permissions, participation, and connection eligibility. Do not initiate delivery to a `DISCONNECTING` Runtime. Before external submission, persist attempt information to distinguish unattempted from interrupted/uncertain delivery.
6. It attempts delivery through the receiving Runtime's supported integration, or the supported Owner input boundary for a ProjectRole-to-Owner Message.
7. Confirmed recipient acceptance updates the Envelope in PostgreSQL and establishes the **DELIVERED** receipt. Redis consumer acknowledgements are internal queue operations, not recipient-delivery evidence.

Reliable evidence of active consumption subsequently establishes **READ** and records `read_datetime`. For an Agent, this means entry into its active working context; it does not imply comprehension, agreement, response, or work completion. If consumption cannot be established reliably, retain `DELIVERED`.

A reply is a new Message linked by `reply_to_uid`. The UI exposes history and delivery information; actual Runtime and assignment attribution remain internal and available for Owner inspection.

The three milestones are Node acceptance, recipient integration acceptance, and active consumption. For Owner-directed Messages, `DELIVERED` means durable availability in the Owner's conversation history; `READ` occurs when the Owner views the Message. Platform-specific evidence mechanisms remain integration implementation details under OD-08's resolved rules.

All MVP Project communication passes through the single Node using role-based addressing. Direct Runtime-to-Runtime addressing and Owner-to-Runtime messaging are unsupported. In the future multi-Node topology, communication also passes through Central, including between roles whose occupants share a non-Central Node. Exact remote routing is deferred.

### 4.2 Receipt milestones, evidence, and notifications

| Receipt | What it establishes | What remains unknown |
| --- | --- | --- |
| Node accepted (`NODE_ACCEPTED`) | The Node has durably journaled the Message and accepted pending delivery responsibility, including for an unoccupied recipient role. | Whether the recipient input boundary has received it. A volatile queue insertion is insufficient. |
| Recipient integration accepted (`DELIVERED`) | The supported integration accepted the Message into its inbox or working environment; it may still await consumption. For the Owner, the Message is durably available in conversation history. | Whether the recipient has consumed it. |
| Recipient consumed (`READ`) | The Message entered the Agent's active working context, or the Owner viewed it. | Comprehension, agreement, a response, or completion of requested work. |

Milestones use Envelope attributes and lightweight receipt values identified by Message UID, without a separate persistent Receipt entity. Redis acknowledgements, successful transport requests, and adapter invocation alone establish neither delivery nor consumption. Prefer supported Agent host events; where appropriate, the receiving Runtime may explicitly acknowledge Message consumption through MCP or a native interface. Evidence mechanisms may differ by platform. If consumption cannot be reliably established, retain `DELIVERED`; never infer `READ` solely from elapsed time.

Use hybrid push-and-pull notifications: return `NODE_ACCEPTED` after confirmed durable submission, then asynchronously notify the sender of `DELIVERED`, `READ`, `HELD`, `FAILED`, and `CANCELLED` changes. Runtimes can query the current status of their sent Messages through MCP or the native Node interface. Reflect changes in the UI in real time where available. Commit status and receipt history to PostgreSQL before publishing transient Redis Pub/Sub notifications. PostgreSQL is authoritative for status and receipt history, so missed notifications never lose receipt information.

Routine receipt notifications must not automatically initiate Agent reasoning turns or require acknowledgements of acknowledgements. Preserve ProjectRole-only communication; receipt values and queries must not expose other Runtime identities or internal assignment attribution. Do not introduce a separate receipt subsystem, notification framework, or additional persistent entities. Retry, cancellation, and uncertain delivery follow resolved OD-09.

An acknowledgement timeout is an uncertain outcome, not proof that acceptance failed. At-least-once delivery preserves Message identity and relies on deterministic recipient-side idempotency. An uncertain handoff may be retried against the same eligible Runtime only when its integration reliably supports idempotent acceptance; otherwise retain `HELD` for reconciliation or Owner intervention. Exactly-once Agent execution is not a promise of this architecture.

### 4.3 Addressing and attribution

All Project messaging uses only these participant paths: **Owner → ProjectRole**, **ProjectRole → Owner**, and **ProjectRole → ProjectRole**. A Runtime knows its own identity, its assigned ProjectRole, and other participating ProjectRoles. Ordinary Runtime-facing communication does not expose which Agents, Runtimes, Machines, providers, or models occupy those roles. Runtime administration and diagnostics remain separate from messaging.

The Node resolves recipient RoleAssignments internally and retains actual Runtime identities and assignment attribution for history and Owner inspection. It enforces current role permissions and participation eligibility at acceptance and delivery. Owner attribution follows OD-03's local desktop assumption; sending Runtime attribution is established through its authenticated Session and authorized role.

Messages may target unoccupied roles: the Node accepts and journals these orphan Messages, retaining them pending delivery. Eligible pending Messages that are undelivered or whose previous attempts definitively failed follow the role's current occupant, without changing the Message or UID. An unsuccessful attempt with established non-delivery is distinct from permanent terminal `FAILED`. Uncertain or in-flight delivery stays associated with the attempted Runtime until resolved and is not automatically redirected to a replacement. `DELIVERED` and `READ` Messages retain attribution and are not automatically redelivered. The Node verifies current RoleAssignment and participation eligibility before each attempt; section 4.6 defines safe retries.

Messages convey requests and information; they do not grant authority. Role-scoped consequential operations require current authorization when the operation occurs. Historical attribution must survive later renames, suspension, reassignment, and retirement.

### 4.4 Runtime-facing interfaces and messaging infrastructure

For the MVP, the Node is one independent native Python 3.15+ process under the Owner's ordinary Windows account, hosting FastAPI endpoints and an MCP server through the official Python MCP SDK. Both interfaces consume the same Node application services; do not duplicate business logic, authentication, authorization, or message-processing behavior between them.

MCP is the preferred Agent-facing integration mechanism. Native interfaces and small platform-specific adapters may be used where necessary for actual bidirectional communication. Lighthouse RuntimeSessions remain independent of MCP connection or protocol session lifecycles. Tool availability or a protocol notification is not evidence that an idle Agent will handle a Message; actual integration remains OD-01, following OD-08's resolved delivery/consumption evidence rules.

Redis Streams provide asynchronous delivery queues; Redis Pub/Sub provides real-time notifications; RuntimeSessions are managed through Redis, using expiring keys where practical for temporary Session/heartbeat state. PostgreSQL remains authoritative for Messages, Envelopes, receipts, history, and pending delivery responsibilities. Redis is neither their sole custodian nor a competing source of persistent authority. Resolved OD-07 defines acceptance/recovery; OD-13 fixes retention and historical restoration. Redis configuration and Stream organization remain bounded implementation design.

Use established libraries and their native functionality. Do not implement a custom MCP protocol or add a generic transport framework, plugin framework, Redis cluster, or additional worker framework. Verify library compatibility with Python 3.15+ during implementation preparation, and keep deployment/configuration appropriate to the single-Machine MVP. Those checks and implementation have not begun in this draft.

### 4.5 Message and Envelope domain models

Define two cohesive native domain dataclasses. **Message is immutable upon creation:**

| Attribute | Type |
| --- | --- |
| `uid` | UUID |
| `project_uid` | UUID |
| `sender` | Owner or ProjectRole reference |
| `recipient` | Owner or ProjectRole reference |
| `content` | str |
| `created_datetime` | UTC datetime |
| `reply_to_uid` | UUID or None |

**Envelope contains mutable delivery state:**

| Attribute | Type |
| --- | --- |
| `message` | Message |
| `status` | MessageStatus enum |
| `sent_datetime` | UTC datetime or None |
| `accepted_datetime` | UTC datetime or None |
| `delivered_datetime` | UTC datetime or None |
| `read_datetime` | UTC datetime or None; default None |
| `status_reason` | str |

Only the Envelope's delivery attributes may change; its contained Message must never be modified or replaced. The Envelope has no independent UUID: Message UID identifies the communication throughout delivery. Every timestamp is timezone-aware UTC. These objects do not imply separate database tables, repositories, or services.

The initial **MessageStatus** vocabulary is:

| Status | Meaning |
| --- | --- |
| `SENT` | Submitted by the sender; Node acceptance is not yet confirmed. Initially a sender-side state. |
| `NODE_ACCEPTED` | Durably accepted by the Node; the first authoritative Node journal state. |
| `DELIVERED` | Accepted into the recipient integration's inbox or working environment; may await consumption. |
| `READ` | Actively consumed: entered the Agent's active working context, or viewed by the Owner. Not comprehension, agreement, response, or work completion. |
| `HELD` | Awaiting reconciliation or intervention. |
| `FAILED` | Terminal delivery failure. |
| `CANCELLED` | Explicitly cancelled before confirmed recipient acceptance, where non-delivery is established. |

Delivery policies are resolved in OD-09 and section 4.6. MVP payloads have one sender, one recipient, one Project, plain text or Markdown content, and optional reply correlation. Broadcasts, group messaging, attachments, specialized Message subclasses, and structured WorkAssignments are outside MVP. Exact persistence mappings, participant reference representation, content limits, and delivery mechanics remain bounded design; do not introduce a generic messaging framework, separate delivery subsystem, or unnecessary domain entities.

### 4.6 Delivery ordering, retries, and cancellation

Unoccupied roles and disconnected Runtimes are normal conditions, not delivery failures; pending Messages stay durably journaled in PostgreSQL. A busy Runtime may accept into its supported inbox without consuming immediately, preserving the `DELIVERED`/`READ` distinction. Confirmed permanent delivery failures produce terminal `FAILED`; a retryable unsuccessful attempt alone does not.

Deliver FIFO by original Node acceptance order per recipient ProjectRole. Different roles may receive concurrently; a blocked or unavailable role must not impede others. `HELD` Messages may be bypassed by subsequent Messages to the same role. Preserve original Message timestamps regardless of delivery order. These are logical delivery rules, not requirements for separate Redis Streams or worker processes per role, nor promises about Agent consumption or work-completion order.

Use at-least-once delivery with idempotent consumption. Retries preserve the complete immutable Message and UID. Identical duplicate submissions return existing status; a different Message submitted under an existing UID is rejected. The receiving Runtime integration recognizes previously accepted Message UIDs, suppresses duplicate consumption, and returns the appropriate acknowledgement. Prefer deterministic integration-layer detection over AI memory or reasoning; duplicate detection must survive reconnects and ordinary restarts.

Uncertain delivery may be retried against the same Runtime only with reliably idempotent acceptance and current assignment/participation eligibility. Otherwise retain `HELD` pending reconciliation or Owner intervention. Never automatically redirect an uncertain handoff to a replacement Runtime. Use finite attempt timeouts and reasonable bounded retry backoff; exact values and integration-specific duplicate detection remain bounded implementation design. Do not guarantee exactly-once Agent execution.

Messages do not automatically expire in the MVP: pending Messages may remain undelivered indefinitely. The Owner may explicitly cancel a pending Message only when non-delivery is established. Delivered Messages cannot be recalled. `HELD` Messages remain visible until reconciled or explicitly resolved. Finite operation timeouts/retry delays do not impose a finite Message lifespan; resolved OD-13 retains persistent history indefinitely, without MVP purging infrastructure.

Leverage Redis and existing PostgreSQL Message/Envelope persistence. Do not introduce priority queues, dead-letter infrastructure, configurable retry frameworks, distributed locking systems, or separate delivery entities for the MVP.

## 5. Node operation, presence, and journal

### 5.1 RuntimeSession lifecycle

The Owner explicitly registers each Runtime with a persistent, unique Lighthouse identity. Lighthouse generates a unique asymmetric public/private key pair, retains the public key, and securely provisions the private key to the intended Runtime integration. Credentials remain distinct from persistent Runtime identity.

When establishing a RuntimeSession, the Runtime proves possession of its private key to the Node. The Node verifies that proof using the registered public key and confirms current permission to participate. Subsequent Messages and heartbeats use the authenticated Session, without a new asymmetric challenge for each operation.

The Node manages one current authenticated Session per Runtime through Redis. Reconnecting preserves Runtime identity. The Runtime integration sends a valid heartbeat every **15 seconds**, programmatically and independently of Agent reasoning/execution. The Session expires after **60 seconds without a valid heartbeat**; other Message traffic does not substitute for a heartbeat. Expired, revoked, or lost transient Sessions require fresh authentication. Suspension, retirement, or credential revocation invalidates current Session authority. Use Redis expiration where practical, without per-heartbeat asymmetric challenges or separate heartbeat infrastructure.

An independent heartbeat path remains responsive when observation is slow or unavailable. Observation failures must not block heartbeat processing or otherwise functional messaging.

### 5.2 Connection, operational state, and participation

Keep these three dimensions conceptually independent in domain values and the UI. **ConnectionState** is a native domain enum:

| State | Meaning |
| --- | --- |
| `CONNECTED` | A current authenticated Session with timely heartbeats. |
| `DISCONNECTING` | The participant explicitly communicated its intention to disconnect. |
| `DISCONNECTED` | No current valid Session. |

A voluntary intentional-shutdown notification enters `DISCONNECTING`: the Node stops initiating new Message deliveries to that Runtime, while outstanding deliveries may finish gracefully. If shutdown is interrupted, normal Session expiration still applies. Do not introduce elaborate shutdown negotiation or acknowledgement protocols. This connection vocabulary can also describe future non-Central Node connections to Central, without implementing multi-Node functionality now.

**OperationalState** is an independent native domain enum:

| State | Meaning |
| --- | --- |
| `IDLE` | Not executing work and available for new work. |
| `BUSY` | Currently executing work; no maximum BUSY duration. |
| `AWAITING_INPUT` | Outstanding work is blocked pending input, clarification, or approval. |
| `UNKNOWN` | Current operational state cannot reliably be established. |

Operational state determines neither Session validity nor administrative authority nor whether an integration can accept inbox Messages. Support Agent-/Runtime-reported and Node-observed information; prefer supported automatic host observation where practical and accept good-faith Runtime reports. Retain observation timestamps and basic source attribution. Do not present stale observations as current or refresh their source timestamps merely because heartbeats continue; use `UNKNOWN` when reliable information is unavailable. A live Node or heartbeat does not establish useful work or work completion.

**Administrative participation** has two states, represented within the Runtime's administrative lifecycle if appropriate:

| State | Meaning |
| --- | --- |
| `ENABLED` | The Runtime is permitted to participate. |
| `SUSPENDED` | The Owner temporarily prohibited participation; current Session authority is invalidated. |

Reactivation requires explicit Owner action and fresh Runtime authentication. Participation is independent of connectivity and operational state; reports/heartbeats do not change administrative intent. Do not add `DRAINING` or a separate participation management subsystem. Resolved OD-11 preserves occupancy during suspension/disconnection and closes the assignment on explicit release/replacement or permanent Runtime retirement. Host-specific observation/freshness mechanics remain bounded design; no identical platform capabilities, independent verification of every report, or elaborate 2.5 presence/capability evidence machinery is required.

### 5.3 Local journal and recovery

PostgreSQL is authoritative for immutable Messages, mutable Envelope state, communications history, receipts, pending delivery responsibilities, and persistent administrative/identity records. The Node's logical journal uses that existing persistence, not a separate file database or Backend-maintained copy. Successful PostgreSQL commit precedes `NODE_ACCEPTED`; Redis queue state cannot establish durable custody.

If Redis is unavailable, the Node continues validating and accepting Messages into PostgreSQL; delivery resumes when Redis returns. If PostgreSQL is unavailable, new Messages cannot be accepted and successful durable acceptance receipts cannot be issued. Sender authority remains required during degraded operation; lost transient RuntimeSessions require fresh authentication.

After an ordinary application/Node restart or Redis state loss, the Node recovers eligible pending responsibilities from PostgreSQL Message/Envelope records and reconstructs Redis queues where necessary. Lost RuntimeSessions require fresh authentication. Transport submissions may repeat under OD-09's idempotent-consumption rules; persist attempt information before external submission and retain unsafe uncertain outcomes as `HELD`. Historical restoration is different: restored pending Messages require Owner review before delivery, even when ordinary automatic recovery/retry would otherwise apply.

Orphan Messages stay durably journaled in PostgreSQL. Do not continuously circulate undeliverable Messages through Redis; queue eligible pending UIDs when a recipient role becomes occupied and delivery becomes possible.

Do not require coordinated Redis/PostgreSQL backups, distributed transactions, or a separate persistent outbox subsystem. Favor existing Message/Envelope persistence for pending-delivery recovery without requiring additional domain entities. Redis configuration, Stream organization, database mappings, and recovery scheduling remain bounded implementation design. Delivery policies follow OD-09; retention and manual restoration are resolved in OD-13.

### 5.4 Expected failure behavior

| Event | Required outcome for the MVP | Detail still to decide |
| --- | --- | --- |
| Frontend closes | Native Node continues independently, subject to OD-02/OD-07 dependency availability. Reopening the UI retrieves retained history and honest state. | CLI and Settings Start/Stop controls are resolved in OD-12; launcher mechanics remain bounded design. |
| Node is intentionally stopped | Allow outstanding delivery operations to finish within reasonable bounds or preserve recoverable state. Restart recovers pending responsibilities from PostgreSQL; Runtimes reauthenticate where necessary. | Exact stop/launcher/process-management mechanics remain bounded design. |
| Backend becomes unavailable | Node operates independently under OD-02, respecting current persisted authority. Redis-degraded acceptance follows resolved OD-07; administrative changes remain Backend-owned. | Platform-specific evidence mechanisms remain integration implementation. |
| Runtime is busy or offline | Normal operation: retain pending Messages without automatic expiry. A busy Runtime may accept inbox delivery before consumption. Other roles keep progressing. | Exact timeouts/backoff and integration mechanisms remain bounded design. |
| Runtime announces shutdown | Enter `DISCONNECTING` and stop new deliveries to it; outstanding deliveries may finish. Interrupted shutdown still follows 60-second heartbeat expiry. | Voluntary notification; no elaborate shutdown negotiation/acknowledgement protocol. |
| Observation fails or becomes stale | Report `UNKNOWN` when current operational state cannot be established; keep timestamps/source honest. Heartbeats and otherwise functional messaging continue. | Supported host interfaces and freshness mechanics remain bounded design. |
| Node restarts | Recover eligible pending responsibilities; preserve integration duplicate detection. Uncertain handoffs use the same-Runtime idempotency rule or stay `HELD`. Lost transient Sessions require fresh authentication. | Recovery scheduling and integration mechanisms remain bounded design. |
| Historical backup is restored | Keep participation disabled until restored credentials/Sessions are invalidated, authorized Runtimes receive fresh keys, and restored roles/permissions/lifecycle are reviewed. Restored pending Messages stay held for Owner review. | Manual OD-13 procedure; no automatic detection of out-of-band restoration. |
| Receipt response/notification is missed | Query PostgreSQL-backed status/history by Message UID; timeout alone does not decide acceptance or consumption. Identical Message resubmission returns existing status. | Hybrid querying and safe retry policies are resolved in OD-08/OD-09. |
| Participation is revoked | Invalidate current Session authority and deny new unauthorized attempts. Recheck RoleAssignment/eligibility before attempting delivery; already delivered input cannot be recalled. | Uncertain/in-flight delivery stays associated with the attempted Runtime until resolved. |
| PostgreSQL is unavailable or the journal is full | New acceptance fails visibly and finitely; no successful durable acceptance receipt is issued. Existing persistent records are not automatically purged to make room. | Operational capacity and exact recovery mechanics remain bounded design. |
| Redis is unavailable or loses state | Continue validated acceptance/journaling in PostgreSQL; resume delivery and recover eligible pending work when Redis returns. Do not infer delivery from queue acknowledgements. | Redis configuration and recovery scheduling are bounded implementation design. |

## 6. Identity, authority, roles, and safeguards

### 6.1 Proportionate local trust

The MVP is a trusted, single-user, local deployment: the human operating the Lighthouse desktop is presumed to be the Owner, and registered Agents are assumed to act in good faith. Hostile users, malicious local processes, and compromised Machines are outside the MVP threat model. The ordinary workflow, including Codex and Dot sharing a Windows account, is preserved.

No separate Owner authentication subsystem is required: no Owner login/password, Windows Hello or WebAuthn, independent Owner Sessions, operation-specific authentication challenges, or separate administrative recovery credentials. Administrative functionality remains logically separate from Runtime-facing functionality; registration or Runtime authentication does not grant Owner authority.

Existing Host/Origin, session-CSRF, bounded JSON, finite-attempt, no-store, and credential protections remain in force without expansion into a new Owner authentication subsystem. Independent Owner authentication and stronger administrative security may be reconsidered post-MVP when deployment expands beyond this trusted local model.

Runtime authentication remains required and follows resolved OD-04: per-Runtime asymmetric keys establish a temporary authenticated Session, which carries subsequent communication. Library, algorithm, provisioning, key-protection, and Session-representation details remain bounded technical design. A future Machine mTLS channel is transport evidence, not Agent authentication. The existing health-only Caddy surface is not an Agent messaging endpoint and is not expanded by this document.

### 6.2 Role cardinality, Permissions, and lifecycle

**Cardinality and history:** An Agent may have multiple independently operating Runtimes. A Runtime may occupy at most one ProjectRole across the entire installation at any time; a ProjectRole may have at most one Runtime occupant and may be unoccupied. Enforce these constraints with ordinary application logic, PostgreSQL integrity constraints, and transactions. The Owner assigns roles explicitly; capability matching, automatic role selection, and load balancing are not MVP behavior.

ProjectRole and RoleAssignment remain distinct. A configurable ProjectRole defines identity, responsibilities, and Permissions within a Project. RoleAssignment records the Runtime relationship and assignment/release timestamps. Close assignments without overwriting their historical Runtime-to-Role relationships. Do not create specialized Python subclasses for individual roles.

**Permission definitions:** Permissions identify discrete supported operations using `MAJOR_NOUN.MINOR_NOUN.VERB`:

| Part | Meaning |
| --- | --- |
| `MAJOR_NOUN` | Broader domain or resource context. |
| `MINOR_NOUN` | Specific resource or functional area. |
| `VERB` | Permitted operation. |

Examples are `PROJECT.DETAILS.READ`, `PROJECT.ROLE.READ`, `PROJECT.MESSAGE.SEND`, `PROJECT.MESSAGE.RECEIVE`, and `PROJECT.MESSAGE.REPLY`. These illustrate naming, not the complete MVP catalog. Lighthouse defines the supported catalog in code and expands it as actual functionality is introduced. During role creation/editing, the Owner selects its Permissions.

Permissions belong to ProjectRoles, not Agents, Runtimes, or RoleAssignments; replacing an occupant does not change them. The conceptual ProjectRole-to-Permission relationship is many-to-many, without prescribing its persistence representation.

**Permission evaluation:** Keep the Permission definition separate from evaluating a Runtime's contextual authority. For an applicable Project/resource operation, evaluate:

1. The Runtime is authenticated and permitted to participate.
2. It has a current RoleAssignment.
3. The operation applies to the Project associated with that ProjectRole.
4. The ProjectRole possesses the required Permission.
5. The specific resource is within that operation's permitted context.

The Node enforces applicable communication Permissions using current administrative state. Permission names do not grant authority outside their Project/resource context; unassigned Runtimes have no Project communication authority. A stale assignment cannot authorize a new consequential operation.

Use straightforward contextual checks that can become more granular as functionality requires. Do not introduce a generic policy engine, permission inheritance, wildcard Permissions, per-Runtime overrides, global checker registries, or elaborate contextual authorization frameworks. The precise catalog, persistence mappings, and service interfaces remain bounded implementation design, described in Lighthouse terminology.

**Lifecycle and occupancy:** Disconnection, intentional shutdown, Session expiration, operational state changes, and administrative suspension do not release RoleAssignment occupancy. Suspension prohibits participation and invalidates Session authority; explicit Owner reactivation requires fresh Runtime authentication. Explicit unassignment, reassignment, or permanent Runtime retirement closes the applicable assignment while preserving history. Retirement invalidates Session authority as established in OD-04. Occupancy never implies current eligibility; broader Machine administration remains deferred.

**Atomic role replacement:** The Owner may replace a role's occupant through one administrative operation that closes the previous assignment and creates its replacement atomically. If the proposed replacement Runtime already occupies another ProjectRole, reject the operation without changing the existing assignments. Do not implicitly release unrelated assignments or initiate reassignment cascades. Keep the role's Permissions unchanged and preserve OD-06/OD-09 pending-message behavior and historical delivery attribution.

### 6.3 Capabilities and evidence

Record the integration facts needed to operate the chosen MVP hosts: supported send/receive path, available observations, known limitations, and verification status. Declared, observed, verified, and Owner-accepted information are different forms of evidence. None alone grants permission or proves useful work.

The larger immutable/versioned manifest system, capability profiles, acceptance engine, and automated capability-based coordination are post-MVP. Essential host compatibility and receipt evidence cannot be deferred behind those future features.

### 6.4 Administrative audit and protected information

Maintain a simple, attributable audit trail for consequential administrative actions:

- Agent/Runtime registration, suspension, reactivation, and retirement.
- Runtime credential generation, replacement, and revocation.
- Role assignment, release, and reassignment.
- ProjectRole Permission changes and Owner-initiated Message cancellation.
- Historical backup restoration and recovery.

A basic record identifies action, actor, affected resource, UTC timestamp, and relevant descriptive information. Successful administrative changes and required audit records commit atomically where applicable; external/protected-store uncertainty remains explicit, without a distributed transaction. Reference retained Message/Envelope/RoleAssignment information rather than duplicating its contents/history. Routine heartbeats, observations, Redis operations, and ordinary API requests do not require permanent Lighthouse administrative audit records. Exact audit persistence mappings remain bounded design.

Private keys, bearer tokens, passwords, enrollment secrets, and credential-bearing URLs stay outside conversation context, prompts, Git, logs, examples, fixtures, and message/audit payloads. Preserve the existing CredentialStore Protocol and OpenBao protection for GitHub credentials, including manual Shamir unseal and least-privilege AppRole/TLS. Node/Runtime key protection and secure provisioning remain bounded technical design under OD-04; plaintext or platform-store fallback is not implied. Tests must not inspect real protected credentials.

### 6.5 Ordinary restart versus historical restoration

Ordinary application/Node restart recovers pending responsibilities from PostgreSQL, reconstructs Redis queues where necessary, and requires fresh authentication for lost RuntimeSessions. Resume under established delivery/idempotency rules. Redis operational state is replaceable and does not require coordinated backup with PostgreSQL.

Historical restoration follows a documented Owner-operated procedure using the existing [PostgreSQL foundation](../postgresql.md) and [PostgreSQL/OpenBao backup and restore foundation](../openbao.md#coordinated-backup-and-restore), preserving existing vault custody/unseal controls:

1. Stop the Backend and Node.
2. Restore persistent data through the documented restoration procedure.
3. Clear Lighthouse's transient Redis state.
4. Invalidate all restored Runtime credentials and Sessions before permitting participation.
5. Review restored RoleAssignments, Permissions, and administrative lifecycle states.
6. Generate/provision fresh key pairs for Runtimes the Owner explicitly authorizes to participate.
7. Hold restored pending Messages for Owner review before resuming their delivery.
8. Resume normal operation after recovery is complete.

Previously revoked credentials must not become valid merely because an older snapshot was restored. Do not automatically redeliver restored pending Messages whose subsequent delivery history may have been lost; keep them `HELD` until Owner review/resolution. This manual procedure is the trusted local MVP recovery boundary; automatic detection of unauthorized or out-of-band database restoration is not required.

Do not introduce protected authority epochs, additional Lighthouse recovery credentials, distributed reconciliation, coordinated Redis backups, automated credential migration, or dedicated recovery services. Existing OpenBao operator controls remain unchanged. Exact recovery command mechanics remain bounded implementation design; this specification does not perform a restoration.

### 6.6 Retention and transient operational information

Retain indefinitely for the MVP:

- Messages and Envelopes, including delivery/read timestamps and retained communication/receipt information.
- Historical RoleAssignments.
- Retired Agent and Runtime records.
- Administrative audit records.

Operational information stays transient: RuntimeSessions are managed through Redis; heartbeats retain current connectivity rather than history; observations retain the latest available observation with its timestamp/source; diagnostic logs use ordinary log rotation. Do not introduce configurable retention policies, automatic Message expiration, archival services, database partitioning, or automated purging for the MVP.

## 7. Application architecture and persistence

The [Craig Architecture standards](../../architecture/standards/README.md), [Lighthouse bindings](../../architecture/lighthouse-bindings.md), and [development verification contract](../__ai__.md#verification-contract) remain the implementation baseline. This draft proposes new responsibilities without pre-creating a class, table, repository, or package for every noun.

- Use native domain values and domain-owned errors; keep domain policy independent of transport, MCP, queue libraries, Pydantic, and SQLAlchemy.
- Application-owned Protocols describe required behavior and failures, with explicit dependency injection. Service input/output models belong in `services/models`; ORM records and repositories belong in infrastructure.
- Python 3.15+, absolute `src.backend` imports, and meaningful Google-style production docstrings remain required. OD-05 selects the FastAPI/official Python MCP SDK stack; resolved OD-12 selects native Windows execution and the `lighthouse_node` entry point.
- PostgreSQL 17, `lighthousedb.public`, SQLAlchemy 2.x, Psycopg 3, and Alembic remain the authoritative application persistence stack. Alembic alone provisions/evolves schema; startup does not. OD-05 permits Redis for messaging/transient responsibilities without another source of persistent authority; OD-13 fixes indefinite retention and Redis-managed Sessions. Exact persistence mappings and Alembic revisions remain bounded implementation design; this documentation creates no schema.
- Services own short explicit transaction scopes; infrastructure owns Session, commit/rollback, and cleanup. Shared repositories do not commit independently. Preserve nested rollback-only behavior and uncertain-commit recovery.
- End database reads before external/network/protected-store I/O; revalidate current authority in a fresh final scope. Do not hold a transaction while waiting for an Agent to receive or answer a Message. Do not add a generic UoW, global/current-session lookup, or cross-thread SQLAlchemy Session sharing.
- Concurrency constraints must protect the selected role cardinality, enrollment binding, current Session, and Message acceptance rules. A request identifier is not by itself durable idempotency or proof of current authorization.
- Preserve the Release 0.2.0 Project contract: permanent GitHub repository and Repo Account association, existing identity/external numeric IDs, and ordinary name/description-only updates. Keep Agent Registry and communication concepts independent of GitHub-specific implementation details. Resolved OD-15 places nonrepository Projects and additional integrations outside MVP, without new Project types/subclasses, speculative provider/repository frameworks, or generalized content abstractions.

### 7.1 Native Node packaging and lifecycle

Run the MVP Node as an independent native Python 3.15+ process under the Owner's ordinary Windows account, with FastAPI and the official Python MCP SDK in that process. PostgreSQL, Redis, OpenBao, and Caddy are containerized infrastructure. Keep communication local to the Machine without additional LAN exposure.

Use `src/backend/services/lighthouse_node/__main__.py` as the application entry point. Name the package `lighthouse_node` rather than `node` to avoid confusion with Node.js. Backend and Node are independent running processes in the same codebase: share applicable domain models, Permission definitions, application contracts, and infrastructure implementations. Each process owns its dependency composition, database Sessions, and transaction scopes; do not duplicate architectural layers to accommodate the second process.

Provide an independent command-line entry point for starting/stopping the Node, Start/Stop Node controls in Lighthouse Settings, and basic Node health reporting and operational logging. Closing the frontend or Backend must not stop the Node, subject to OD-02/OD-07 dependency availability. During intentional Node shutdown, allow outstanding delivery operations to finish within reasonable bounds or preserve their recoverable state. On restart, recover pending delivery responsibilities from PostgreSQL; Runtimes reauthenticate where necessary.

Exclude Windows Service installation, automatic startup at Windows boot/sign-in, automatic process supervision/restart frameworks, containerized Node deployment, distributed Node management, and separate diagnostics infrastructure from the MVP. Exact launcher mechanics, local endpoints, and process-management details remain bounded implementation design. This draft specifies the future entry point and controls; it does not create or launch them.

## 8. Bounded MVP acceptance

The MVP finish line is a usable local collaboration workflow among 3–4 independently operating Runtimes, covering the required platforms in OD-01. It does not require the future 100-Runtime architecture or every 2.5 administrative mechanism.

| Acceptance area | Required evidence |
| --- | --- |
| Identity and enrollment | Owner registers/enrolls the selected Runtimes, each has a distinct identity, and reconnect preserves the intended working-context binding. Unauthorized or suspended participation is rejected. |
| Runtime authentication and Sessions | Demonstrate private-key possession at Session establishment, one current Session per Runtime, Session reuse for Messages/heartbeats, and expiry/revocation/key replacement requiring fresh authentication. Private keys never enter conversation context, prompts, logs, or Git. |
| Node interfaces and infrastructure | Verify Python 3.15+ library compatibility during implementation preparation. Demonstrate FastAPI and official-SDK MCP interfaces in one Node process using shared services and consistent authentication/authorization/message behavior, Redis Streams delivery, and Pub/Sub notifications. |
| Role cardinality and lifecycle | Verify multiple Runtimes per Agent, installation-wide one-role-per-Runtime and one-occupant-per-role constraints, and unoccupied roles. Disconnection, expiry, operational changes, and suspension preserve occupancy; explicit release/replacement/retirement closes assignments with timestamps/history retained. |
| Permissions | Owner selects from the supported code catalog during role creation/editing. Verify authentication, participation, current assignment, Project, required Permission, and resource scope. Unassigned Runtimes cannot perform Project communication; occupant replacement preserves role Permissions. |
| Atomic role replacement | Close the previous assignment and create its replacement atomically. A replacement Runtime occupying another role causes rejection without assignment changes or cascades. Preserve Message/receipt history and pending-role routing. |
| Bidirectional collaboration | Demonstrate Owner-to-ProjectRole, ProjectRole-to-Owner, and ProjectRole-to-ProjectRole messages and linked replies in actual Agent contexts. Runtime-facing views expose roles; the Owner can inspect internal Runtime/assignment attribution. Direct Runtime addressing is unsupported. |
| Role reassignment and history | Journal unoccupied-role Messages. Eligible undelivered Messages and definitively unsuccessful attempts follow the current occupant. Uncertain/in-flight handoffs stay with the attempted Runtime until resolved; `DELIVERED`/`READ` history is retained without automatic redelivery. Recheck current assignment/eligibility. |
| Receipt evidence | Distinguish durable Node acceptance, integration acceptance, and active consumption. Verify Owner history availability versus actual viewing. Reliable Agent consumption evidence yields `READ`; without it retain `DELIVERED`. Queue/transport success or elapsed time alone cannot establish reading or completion. |
| Sender notifications | Return durable acceptance, push subsequent status changes, and support sent-Message status queries. Recover missed Pub/Sub notifications from PostgreSQL status/history and update the UI in real time where available. Routine receipts trigger neither Agent reasoning turns nor acknowledgement loops, and expose no other Runtime identities. |
| Node packaging and independence | Start/stop the native Windows Node independently through CLI and Lighthouse Settings. Verify its single FastAPI/MCP process, basic health/logging, and continued operation when the frontend or Backend closes, subject to dependency availability. Share applicable layers while keeping process composition/Sessions/transactions separate. |
| Node shutdown and restart | Outstanding deliveries finish within reasonable bounds or retain recoverable state. Restart recovers pending responsibilities from PostgreSQL and reauthenticates Runtimes where necessary. Verify the MVP does not depend on Windows Services, boot/sign-in startup, supervision/restart frameworks, containerized Node deployment, distributed management, or separate diagnostics infrastructure. |
| Connection and shutdown | Verify programmatic 15-second heartbeats, expiry after 60 seconds without a valid heartbeat, and fresh authentication after expiration. `DISCONNECTING` stops new deliveries while outstanding deliveries may finish; interrupted shutdown still expires normally, without elaborate negotiation. |
| Honest observation | Display independent connection/operational/participation states with timestamps/source. Support good-faith reports and available host observation; stale/unavailable state yields `UNKNOWN`. BUSY has no maximum duration and does not invalidate Sessions or determine inbox acceptance. Observation failure cannot block heartbeats or otherwise functional messaging. |
| Participation | Suspension invalidates current Session authority while preserving occupancy. Explicit Owner reactivation requires fresh Runtime authentication; reports/heartbeats cannot enable participation. Permanent retirement closes the applicable assignment without losing history. |
| Delivery custody and recovery | Verify commit before `NODE_ACCEPTED`, UID queue references, Redis-outage acceptance, PostgreSQL-outage rejection, and restart recovery. Repeated submissions/queue entries must not cause duplicate consumption; detection survives reconnects/restarts. Reject changed Messages under an existing UID. Verify same-Runtime idempotent retry versus `HELD` fallback. Lost transient Sessions require fresh authentication. |
| Ordering and cancellation | Verify per-role acceptance-order FIFO, concurrency across roles, and `HELD` bypass without blocking other roles. Pending Messages do not auto-expire; finite attempts/backoff do not shorten their lifespan. Only established non-delivery permits Owner cancellation; delivered input cannot be recalled. |
| Retention and audit | Retain the required persistent records indefinitely while Session/heartbeat/observation state stays transient and logs rotate. Verify minimal attributable audits for consequential actions, atomicity where applicable, record references without duplication, and credential exclusion. No routine-event permanent audit, configurable retention, or automated purging is required. |
| Historical restoration | Exercise the Owner-operated procedure: stop Backend/Node, restore through the existing foundation, clear Lighthouse Redis state, invalidate restored credentials/Sessions, review administrative state, and provision fresh authorized Runtime keys. Hold restored pending Messages for Owner review before delivery; no automatic out-of-band restore detection or coordinated Redis backup is required. |
| Existing boundaries | Preserve Release 0.2.0 Project identity and permanent GitHub repository/Repo Account association, current provider/credential behavior, local security, transaction ownership, and loopback deployment. The single Node requires no explicit Central designation or distributed functionality. No real protected credentials are inspected by automated tests. |

Use focused automated checks for domain, transaction, delivery, security, and failure behavior, plus actual selected-host integration and Owner UI observations. Synthetic adapters establish only their stated test scope. An API accepting a Message does not prove a real Runtime consumed it or replied.

Record the exact checked commit, commands, tool versions, environments, skips, results, and independent review under the repository verification contract. Earlier G1 results, archived checklists, load results, and health-only mTLS evidence do not prove this new Node architecture. Passing tests alone is not Owner acceptance of a comprehensible collaboration workflow.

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

## 10. Decision register

Entries below distinguish resolved architectural direction from remaining **Open Decision** items. Candidate approaches are review inputs, not decisions. Before the specification is called implementation-ready, each open MVP item needs an incorporated resolution or an explicit approved narrowing of scope. A question may be delegated with a bounded owner and acceptance condition while the draft develops; its result must still be incorporated before readiness. Post-MVP entries need a clear boundary now; they do not require a distributed implementation decision to finish the MVP specification.

### OD-01 — Initial Runtime integrations [MVP; partially resolved]

**Resolved — platform selection and architectural direction (Owner):**

| Platform | MVP requirement |
| --- | --- |
| OpenAI Codex | Required; initial reference integration. |
| OpenAI Dot | Required. |
| Anthropic Claude Code | Required. |
| LM Studio | Desirable if integration avoids disproportionate complexity. |
| General Claude Desktop chat | Post-MVP consideration. |

Develop and validate integrations incrementally, beginning with Codex. Maintain a common, provider-independent Lighthouse Node communication interface, with small, cohesive platform-specific adapters only where necessary. Prefer existing, officially supported integration mechanisms. Avoid GUI automation, simulated keyboard input, terminal scraping, and other fragile workarounds.

**Integration acceptance:** Each supported platform must demonstrate outbound communication to Lighthouse, inbound communication reaching the intended Agent working context, attributable replies, reliable Runtime identification, and honest reporting of supported operational observations and limitations. Identical observation capabilities are not required across platforms. LM Studio integration must establish an independently participating Agent Runtime, distinct from a model merely exposed through an inference API.

**Open Decision — technical feasibility and mechanism selection:** Platform selection does not establish verified integration support. Each platform's supported interfaces, approval/busy behavior, identity binding, observation limits, and actual input/receipt boundaries remain to be validated. Claude Code's Channels mechanism and Agent SDK are candidates for later investigation; neither is selected. This direction does not select dependencies or begin implementation.

### OD-02 — Resolved: app–Node contract and state ownership [MVP architecture]

**Resolved (Owner):** The Backend owns administrative state; the Node owns operational and communication state, as specified in section 3.4. Both directly access the existing PostgreSQL database with independent Sessions and transaction scopes and clearly separated write responsibilities. The Node may read administrative records and continues communication among already authorized Runtimes without the Backend or frontend while required infrastructure and integrations remain operational. OD-05 adds Redis for messaging/transient state; PostgreSQL retains persistent authority without duplicate authoritative state or a synchronization framework. Exact APIs, schemas, transaction implementations, and transports remain subsequent design work rather than unresolved architectural ownership.

### OD-03 — Resolved: Owner authority and local recovery [MVP]

**Resolved (Owner):** The local desktop operator is presumed to be the Owner; registered Agents act in good faith, and hostile users/processes or compromised Machines are outside the MVP threat model. No separate Owner authentication or administrative recovery credentials are required. Preserve existing application security and credential protections and keep administrative functionality logically separate from Runtime-facing functionality, as specified in section 6.1.

Recovery follows resolved OD-13's manual Owner-operated procedure: historical restoration invalidates restored Runtime credentials/Sessions, requires fresh authorized key pairs, and holds restored pending Messages for review before delivery. No protected authority epochs, automated trust reconciliation, or dedicated recovery services are required. Runtime authentication remains OD-04; independent Owner authentication and stronger administrative security may be reconsidered beyond the trusted local MVP.

### OD-04 — Resolved: Runtime enrollment, authentication, and Sessions [MVP architecture]

**Resolved (Owner):** Owner registration, unique Lighthouse-generated asymmetric key pairs, public-key retention, secure private-key provisioning to the intended integration, and Node-verified possession establish the Runtime authentication architecture in section 5.1. Runtime identity persists across reconnects and credential changes. The Node owns one current authenticated Session per Runtime; Messages and heartbeats reuse it rather than requiring individual asymmetric challenges. Suspension, retirement, or credential revocation invalidates authority; expired/revoked Sessions require fresh authentication. OD-10 sets programmatic 15-second heartbeats and expiration after 60 seconds without a valid heartbeat.

**Credential replacement:** The Owner may revoke or replace a Runtime key pair through Lighthouse. Invalidate the previous credential and Session, securely provision a new key pair, and require fresh authentication. Do not implement overlapping credential generations, seamless key migration, Runtime certificate authorities, protected authority epochs, or elaborate automated recovery protocols for the MVP.

**Technical design boundary:** Use an established cryptographic library; no custom cryptography. Prefer existing authentication and credential-protection mechanisms practical for OD-03's trusted local model. Library selection, key algorithms, provisioning/key-protection details, and Redis Session representation remain bounded technical design; OD-13 selects Redis-managed transient Sessions. Private keys must never enter conversation context, prompts, logs, or source control. Do not carry forward 2.5's elaborate authentication, challenge issuance, proof inventory, fencing, or recovery machinery.

### OD-05 — Resolved: MCP and Runtime-facing transport [MVP architecture]

**Resolved (Owner):** Python 3.15+, FastAPI, the official Python MCP SDK, Redis, and the existing PostgreSQL persistence infrastructure are selected. One independent Node Python process hosts both interfaces over the same application services, including business logic, authentication, authorization, and message processing. MCP is preferred; necessary native interfaces and small platform adapters remain permitted. RuntimeSessions are independent of MCP connection/protocol session lifecycles.

Redis supports asynchronous queuing/delivery, real-time notifications, and appropriate transient operational state. PostgreSQL remains authoritative for accepted Messages, receipts, and communications history. Resolved OD-07 selects Streams, Pub/Sub, suitable expiring keys, commit-first acceptance, and PostgreSQL-based recovery; configuration remains bounded design. Use established libraries/native functionality, no custom MCP protocol, generic transport/plugin framework, Redis cluster, or additional worker framework. Verify Python 3.15+ compatibility during implementation preparation; keep deployment/configuration local and proportionate. Exact interface contracts and transport details remain bounded technical design.

### OD-06 — Resolved: Message envelope and addressing [MVP architecture]

**Resolved (Owner):** Project communication is exclusively Owner-to-ProjectRole, ProjectRole-to-Owner, or ProjectRole-to-ProjectRole. The Node resolves occupants internally and retains Runtime/assignment attribution for Owner inspection, without exposing it in ordinary Runtime-facing communication. Sections 4.3 and 4.6 define unoccupied-role acceptance, pending-message reassignment, retained delivered history, and uncertain outcomes under resolved OD-09. Current role permissions and participation eligibility apply at acceptance and delivery.

Section 4.5 defines immutable Message and mutable Envelope dataclasses, their exact attributes, timezone-aware UTC timestamps, and Message UID as the sole communication identity. OD-08 amends the Envelope with `read_datetime` and MessageStatus with `READ`; the immutable Message is unchanged. `SENT` is initially sender-side; `NODE_ACCEPTED` is the first authoritative journal state. Payloads are single-sender/single-recipient, one-Project text/Markdown with optional reply correlation. Persistence mappings, participant reference representation, and content limits remain bounded design; delivery policies are resolved in OD-09. No generic messaging framework, separate delivery subsystem, or additional domain entities are implied.

### OD-07 — Resolved: delivery queue and journal persistence [MVP architecture]

**Resolved (Owner):** PostgreSQL retains Messages, mutable Envelopes, history/receipts, pending responsibilities, and persistent administrative/identity records. Redis Streams carry Message UIDs for delivery, Pub/Sub carries real-time notifications, and expiring keys may hold temporary Session/heartbeat state. Redis is replaceable infrastructure, not sole custody or persistent authority. Sections 4.1 and 5.3 define commit-before-acceptance, authoritative retrieval, pre-submission attempt information, and confirmed-recipient delivery; Redis consumer acknowledgements are internal only.

Redis outages permit continued validated PostgreSQL acceptance/journaling; PostgreSQL outages prevent new acceptance. Recover eligible pending work from existing Message/Envelope records and reauthenticate lost transient Sessions. Resolved OD-09 uses at-least-once delivery with idempotent consumption: uncertain handoffs may retry only against the same eligible Runtime with reliable idempotent acceptance; otherwise remain `HELD`. Orphans wait in PostgreSQL without continual Redis cycling. No coordinated Redis/PostgreSQL backups, distributed transactions, or separate persistent outbox subsystem are required.

Delivery policies are resolved in OD-09; OD-13 sets indefinite persistent retention and manual historical restoration, including fresh keys and held pending Messages. Redis configuration, Stream organization, persistence mappings, and ordinary recovery scheduling remain bounded implementation design. Future independently accepting Node custody is recorded under OD-14, without distributed MVP machinery.

### OD-08 — Resolved: Runtime receipt evidence and sender notification [MVP architecture]

**Resolved (Owner):** Section 4.2 defines `NODE_ACCEPTED`, `DELIVERED`, and `READ`, supported host-event or explicit consumption-acknowledgement evidence, and Owner history/viewing semantics. Envelope gains `read_datetime: datetime | None = None` and MessageStatus gains `READ`; Message remains immutable and unchanged. Unreliable consumption evidence leaves status `DELIVERED`; elapsed time, transport success, Redis acknowledgement, or adapter invocation alone cannot establish consumption.

Return confirmed durable acceptance; asynchronously notify subsequent `DELIVERED`, `READ`, `HELD`, `FAILED`, and `CANCELLED` changes. Runtimes query their sent Messages through MCP/native Node interfaces; UI changes appear in real time where available. Redis Pub/Sub is transient; PostgreSQL status/receipt history survives missed notifications. Routine receipts must not initiate Agent reasoning turns or acknowledgement loops, nor expose other Runtime identities. Use Envelope attributes and lightweight values, not a separate persistent Receipt entity, receipt subsystem, or notification framework. Platform-specific mechanisms remain integration implementation; delivery policies follow resolved OD-09.

### OD-09 — Resolved: delivery failure and concurrency policy [MVP architecture]

**Resolved (Owner):** Section 4.6 defines normal offline/busy behavior, terminal permanent failures, acceptance-order FIFO per recipient role, concurrency across roles, and `HELD` bypass. At-least-once delivery preserves the immutable Message and UID. Identical submissions return existing status; changed Messages under an existing UID are rejected. Receiving integrations deterministically suppress duplicate consumption and acknowledge prior acceptance across reconnects and ordinary restarts, without relying on AI memory.

Uncertain delivery may retry against the same eligible Runtime only with reliable idempotent acceptance; otherwise remain `HELD` for reconciliation/Owner intervention. In-flight/uncertain handoffs are not redirected to replacement Runtimes; eligible undelivered Messages or definitively unsuccessful attempts follow the current role occupant. `DELIVERED`/`READ` history is retained without automatic redelivery. Verify current assignment/eligibility before attempts.

No automatic Message expiry: pending may remain indefinite. Owner cancellation requires established non-delivery; delivered input cannot be recalled, and `HELD` remains visible until reconciled or explicitly resolved. Finite attempt timeouts/backoff do not bound Message lifespan or guarantee exactly-once Agent execution. Exact parameters and integration duplicate detection remain bounded design; OD-13 retains history indefinitely and requires Owner review of restored pending Messages before historical-recovery delivery. No priority queues, dead-letter infrastructure, configurable retry frameworks, distributed locks, or separate delivery entities.

### OD-10 — Resolved: presence, observation, and participation [MVP architecture]

**Resolved (Owner):** Section 5.2 defines independent ConnectionState (`CONNECTED`, `DISCONNECTING`, `DISCONNECTED`), OperationalState (`IDLE`, `BUSY`, `AWAITING_INPUT`, `UNKNOWN`), and administrative participation (`ENABLED`, `SUSPENDED`). Voluntary shutdown enters `DISCONNECTING`, stops new Message deliveries, and permits outstanding deliveries to finish; interrupted shutdown follows normal expiration without negotiation. The connection vocabulary supports later Node-to-Central links, without distributed MVP behavior.

Runtime integrations send programmatic heartbeats every 15 seconds independently of Agent reasoning/execution; Sessions expire after 60 seconds without a valid heartbeat, with fresh authentication required thereafter. Use Redis expiration where practical; no per-heartbeat asymmetric challenge or separate heartbeat infrastructure. BUSY has no maximum duration. Operational state determines neither Session validity, authority, nor inbox acceptance.

Prefer supported automatic observation and accept good-faith reports, retaining timestamps/source; stale or unreliable operational information becomes `UNKNOWN`. Observation failure cannot block heartbeats or functional messaging. Do not require platform parity or verification of every report, or revive elaborate 2.5 presence/capability machinery. Suspension invalidates Session authority; explicit Owner reactivation requires fresh authentication. Participation may reside in the Runtime lifecycle; no `DRAINING` or separate subsystem. Resolved OD-11 defines retirement/occupancy; specific observation/freshness mechanics remain bounded design.

### OD-11 — Resolved: role cardinality, Permissions, and lifecycle [MVP architecture]

**Resolved (Owner):** Section 6.2 establishes multiple Runtimes per Agent, at most one ProjectRole per Runtime installation-wide, at most one Runtime per ProjectRole, and unoccupied roles. ProjectRole is configurable identity/responsibilities/Permissions; RoleAssignment is the timestamped Runtime relationship whose closed history is preserved. Use ordinary application logic and PostgreSQL constraints/transactions, not role-specific subclasses.

Permissions are predefined supported operations named `MAJOR_NOUN.MINOR_NOUN.VERB`, selected by the Owner during role creation/editing and belonging only to the role. Maintain conceptual many-to-many association without selecting storage. Separate definition from evaluation of authentication/participation, current assignment, Project, required Permission, and specific resource context. Node communication checks use current administrative state; unassigned Runtimes have no Project communication authority. No policy engine, inheritance, wildcards, per-Runtime overrides, global checker registry, or elaborate authorization framework.

Disconnection, shutdown, Session expiry, operational changes, and suspension preserve occupancy. Suspension invalidates Session authority; Owner reactivation requires fresh authentication. Explicit release/reassignment/permanent Runtime retirement closes the assignment without losing history. Atomic replacement closes old/creates new together; reject a replacement already occupying another role without implicit unassignment or cascades. Preserve role Permissions, pending Message rules, and delivery attribution. Exact catalog, persistence mappings, and service interfaces remain bounded design; keep architectural descriptions in Lighthouse terminology without external application implementation analogies.

### OD-12 — Resolved: Node packaging and lifecycle [MVP architecture]

**Resolved (Owner):** Section 7.1 defines native Python 3.15+ execution under the Owner's ordinary Windows account, with FastAPI and the official Python MCP SDK in one Node process. PostgreSQL/Redis/OpenBao/Caddy remain containerized infrastructure; no additional LAN exposure. The entry point is `src/backend/services/lighthouse_node/__main__.py`, named to avoid Node.js ambiguity. Share applicable models, Permissions, contracts, and infrastructure with Backend, without duplicating layers; retain separate process composition, Sessions, and transaction scopes.

Provide independent CLI start/stop, Lighthouse Settings Start/Stop controls, and basic health/logging. Node survives frontend/Backend closure subject to dependencies. Intentional shutdown finishes outstanding deliveries within bounds or preserves recoverable state; restart recovers PostgreSQL pending work and reauthenticates Runtimes where necessary. No Windows Service, boot/sign-in autostart, supervision/restart framework, containerized Node, distributed management, or separate diagnostics infrastructure. Exact launchers, local endpoints, and process-management mechanics remain bounded design; no implementation or dependency installation is authorized here.

### OD-13 — Resolved: retention, audit, and restore procedure [MVP architecture]

**Resolved (Owner):** Sections 6.4–6.6 retain Messages/Envelopes and delivery/read information, historical RoleAssignments, retired Agent/Runtime records, and consequential administrative audits indefinitely. Sessions are transient and Redis-managed; heartbeats keep current connectivity, observations keep latest state, and logs rotate normally. No configurable retention, Message expiration, archival service, partitioning, or automated purging. Audit action/actor/resource/UTC time/descriptive information without protected credentials or duplicated retained records; successful administrative changes and required audits commit atomically where applicable. Routine operational/API events need no permanent Lighthouse administrative audit.

Ordinary restart recovers PostgreSQL pending work, reconstructs queues as needed, and reauthenticates lost Sessions under normal idempotency policies. Historical restore uses the eight-step Owner procedure and existing PostgreSQL/OpenBao foundation: stop writers, restore, clear Lighthouse Redis state, invalidate all restored Runtime credentials/Sessions, review administrative state, issue fresh explicitly authorized key pairs, and hold restored pending Messages for Owner review before delivery. Older snapshots cannot silently revive revoked credentials. Restored pending Messages must not be automatically redelivered; automatic detection of unauthorized/out-of-band restoration is not required.

No protected authority epochs, additional Lighthouse recovery credentials, distributed reconciliation, coordinated Redis backups, automated credential migration, or dedicated recovery services. Exact audit mappings and recovery commands remain bounded implementation design; no implementation or new design documents are authorized.

### OD-14 — Resolved: multi-Node admission and Central operation [Post-MVP architecture]

**Resolved (Owner):** Section 9.1 defines a future hub-and-spoke topology using the same Node software. Each Node manages its local Runtimes, Sessions, heartbeats, observations, and journal; Owner-designated Central maintains Node/Runtime associations. Non-Central Nodes communicate exclusively through Central, never directly with one another. Inter-Node Runtime communication always passes through Central; Runtime-facing addressing remains exclusively ProjectRole-based regardless of occupant location or identity.

Each Node independently accepts durable outgoing custody. Non-Central Nodes retain pending Messages during Central outages and forward them through Central upon reconnection, preserving the original immutable Message and UID. No outage permits peer-to-peer Node communication. All remote admission/authentication, designation/replacement, discovery/directory synchronization, transport/routing, distributed receipts/custody transfer/reconciliation, local persistence selection, Central recovery/high availability, Runtime migration, and cloud provisioning/remote administration remain post-MVP implementation.

MVP remains one Machine and one Node, inherently fulfilling Central responsibilities without an explicit designation mechanism. Preserve compatibility with future topology without distributed functionality or additional MVP dependencies.

### OD-15 — Resolved: Project scope beyond repositories [MVP boundary; post-MVP extension]

**Resolved (Owner):** MVP preserves Release 0.2.0's Project identity and permanent GitHub repository/Repo Account association without weakening existing behavior. Agent Registry and communication architecture remain conceptually independent of GitHub-specific implementation details. General-purpose nonrepository Projects are a legitimate future extension, outside MVP and revisited only for an actual product requirement; no additional types/subclasses or speculative provider/repository association framework is required now.

Section 9.4 records GitLab, Bitbucket, Google Drive, and Confluence as potential future integrations that may supplement repository context. They are neither MVP requirements nor implementation commitments and do not justify speculative integration frameworks or generalized content abstractions.

## 11. Review and readiness

External review should first test whether the local end-to-end workflow is useful and understandable, whether the app/Node/Runtime boundaries are coherent, and whether each proposed safeguard addresses an actual MVP failure. Then review the receipt boundaries, real Agent host integrations, state ownership, and the cost of future expansion.

Before implementation planning, resolve or explicitly narrow/delegate the MVP Open Decisions and publish the resulting choices with acceptance evidence requirements. A delegated question remains visibly pending until its result is incorporated; delegation alone does not establish an implementation contract. Record post-MVP exclusions so they cannot reappear as silent MVP prerequisites.

The approved specification should support a small reviewable implementation plan tied to [section 8](#8-bounded-mvp-acceptance), rather than a service inventory or a copied historical checklist. Craig retains architectural acceptance and merge authority. This Draft 1 and its review PR solicit feedback; they do not claim architecture readiness or operational acceptance.

## 12. Preservation map from 2.5

The unchanged [2.5 document](agent-registry-identity-spec.md) remains the detailed source reference. This table accounts for all 28 of its major sections. “Retain” preserves a principle, not every old algorithm or class. “Simplify” keeps the outcome while reopening mechanism. “Defer” moves implementation to post-MVP. “Reconsider” identifies a substantive change requiring explicit review. Old numeric budgets, proof machinery, and pass/gate sequences are not automatically binding on this new architecture.

| 2.5 section | Disposition | 3.0 treatment |
| --- | --- | --- |
| 1. Executive Summary | Retain; simplify | Section 1 makes actual local collaboration the purpose, with one Machine/Node and 3–4 Runtimes. |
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
| 14. Backup Restoration and Authorization Recovery | Retain outcome; resolve manual procedure | Section 6.5 and resolved OD-13 reuse PostgreSQL/OpenBao restoration, invalidate restored Runtime credentials/Sessions, provision fresh authorized keys, and hold restored pending Messages for Owner review. No elaborate recovery infrastructure. |
| 15. Domain Architecture and Craig Architecture Placement | Retain; resolve entry point | Sections 2 and 7 preserve native domain types, contracts, injection, and shared layers. Resolved OD-12 selects `lighthouse_node/__main__.py` with separate process composition and Sessions. |
| 16. Application Service Responsibilities | Retain cohesion; simplify inventory | Sections 3 and 7 assign behavior before services/packages. OD-02 separates administrative/operational state; OD-12 shares applicable implementations without duplicating layers or process-owned resources. |
| 17. Role-Scoped Authorization and Concurrency | Retain; simplify enforcement | Sections 4.3/4.6, 6.2, and 7 require current assignment, Project/Permission/resource checks, and ordinary transactional constraints. OD-09 defines delivery concurrency; OD-11 resolves cardinality and atomic replacement. |
| 18. PostgreSQL Persistence Architecture | Retain persistent authority; extend infrastructure | Sections 3.4 and 7 preserve PostgreSQL 17, UUIDs, Alembic, repositories, and transactions. Resolved OD-07 uses commit-first PostgreSQL custody and existing-record recovery with replaceable Redis Streams/Pub/Sub infrastructure. |
| 19. Backup Restoration and Authority Reconciliation | Retain; consolidate | Section 6.5/OD-13 distinguish ordinary restart from historical recovery. Restored records alone cannot restore authority; manual key replacement and Message review replace automated reconciliation/detection. |
| 20. Interaction with the Future Communication Core | Reconsider scope | Section 4 brings role-addressed messaging, Message/Envelope values, three receipt milestones, and hybrid status notification/querying into MVP. Runtime attribution stays internal; structured WorkAssignments and scheduling remain post-MVP. |
| 21. Bounded Autonomy and Operational Guardrails | Retain authority limits; defer advanced coordination | Sections 3.3 and 6 prevent messages/capabilities granting authority. Section 9 defers autonomous orchestration and Agent launching. |
| 22. Operational and Frontend Requirements | Retain; simplify | Sections 1, 4, 5, and 8 require local conversations, roles, honest state, real-time status where available, and Owner viewing evidence for `READ`. Distributed inventory/control is future work. |
| 23. Explicit Scope Boundaries | Reconsider staging; resolve Project scope | Sections 1, 7, and 9 preserve Release 0.2.0's repository-backed MVP Projects and separate future topology, general-purpose Projects, and optional integrations under resolved OD-14/OD-15. |
| 24. Testing and Acceptance Requirements | Retain evidence discipline; replace scope | Section 8 requires actual selected-host communication and ordinary failure/recovery evidence. Historical results and large-load gates are not new proof. |
| 25. Implementation Planning Requirements | Retain readiness discipline; simplify | Section 11 requires bounded choices and acceptance criteria before implementation planning. This draft is not an implementation handoff. |
| 26. Deferred Technical Parameters | Distinguish decisions from deferred design | Section 10 records resolved architecture, pending OD-01 integration feasibility/mechanisms, bounded technical design, and post-MVP implementation. Old values remain historical proposals rather than silent defaults. |
| 27. Final Architectural Model | Reconsider topology; retain separation | Sections 2–3 define one local Node inherently fulfilling Central responsibilities; section 9/resolved OD-14 extend the same software to Owner-designated Central and other Nodes later, without peer-to-peer bypass. |
| 28. Final Architectural Statement | Retain principles; expand immediate purpose | Identity, trust, authority, and recovery support the concrete MVP purpose: attributable bidirectional collaboration among a small role-assigned team. |
