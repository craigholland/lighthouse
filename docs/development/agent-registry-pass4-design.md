# Pass 4 technical design — Runtime integration, operations and presence

Status: **PROPOSED — Craig's design approval and implementation release pending**.
Baseline: `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`, Alembic `20261202_09`.
Authority: [Specification v2.3](../architecture/agent-registry-identity.md), Owner
Pass 4 assignment, [roadmap](agent-registry-roadmap.md) and
[Pass 3 client contract](agent-registry-runtime-client-contract.md).
Observed evidence and conflicts: [investigation](agent-registry-pass4-investigation.md).
Implementation instructions and gates: [handoff](agent-registry-pass4-handoff.md).

## 1. Decisions for Craig

Only the separate App Server **context** choice below has been accepted in chat.
Everything marked proposed remains a recommendation, not inherited approval.

| ID | Concrete recommendation | Approval significance |
| --- | --- | --- |
| D1 | A separately Owner-operated Codex App Server/TUI context, observed through its explicit local Unix control socket; Windows Python Connector with a narrow PowerShell/.NET helper for socket, CNG/Schannel and DPAPI operations. Pin the tested CLI/schema and packaged helper. Initial production platform is Windows; Linux remains backend/wire conformance until its custody adapter is separately accepted. | Separate context accepted; topology, helper/dependency profile and platform scope proposed. No new Windows account/session or commercial credential service. |
| D2 | Preserve immutable creation/replacement receipts and their 24-hour recovery cutoff. Put current lease and the same execution secret's hash in Session-owned presence state, valid only while the Session remains eligible. Use bounded fresh challenges and nonrenewing heartbeat-result recovery. | Makes unlimited-duration renewed work possible without a second credential or rewriting Pass 3 history. |
| D3 | In Pass 4, Busy/Idle describe observed Agent execution, without asserting a persisted WorkAssignment or useful progress. Waiting flags map to Awaiting input. Unsupported pause evidence is Unknown. Draining is explicit Owner participation intent, with an honest statement that Pass 4 does not control the external host's work admission. | Explicit interpretation needed before implementing the specification's work-oriented wording. No assignment or messaging functionality. |
| D4 | Initially the Owner publishes Agent and Runtime manifests and records verification attestations with fresh grants/audit. A Connector reports the adopted revision and its implementation provenance; it cannot self-certify a green capability or speak for all an Agent's Runtimes. | Establishes a concrete initial publication/verification authority; not a permission system. |
| D5 | Context/Connector observations become stale after 30 seconds without a new accepted sample, independently of the 60-second lease. Keep at most 256 operational change observations per Runtime and at most seven days. Verification evidence has a 24-hour applicability ceiling plus exact revision/environment/epoch matching; history is retained. | New freshness/retention policy, proposed for approval. It never expires a healthy Session or imposes a maximum Busy duration. |

Unchanged approved timing: heartbeat every **15 seconds**, authoritative lease
**60 seconds**, **four** missed heartbeats diagnostic only, **no fixed Busy limit**.
Approval of these documents alone does not authorize a live operation or release
Dot. The Issue needs an explicit implementation release tied to the documentation SHA.

## 2. Components and ownership

```mermaid
flowchart LR
  O[Owner-operated Codex TUI] --> A[Independent Codex App Server]
  C[Windows Connector] -->|read-only metadata via local control socket| A
  C --> J[Protected local attempt journal]
  C --> W[Native Windows helper]
  W -->|Runtime signing and Machine mTLS| P[Caddy Runtime ingress]
  P --> R[Runtime API / presence service]
  R --> D[(Existing PostgreSQL transaction graph)]
  U[Native Owner UI] --> B[Existing Owner API / fresh grants]
  B --> D
```

The Owner starts/stops and operates the Agent host independently. Provider login,
turn submission, approval replies and reasoning stay in that host/TUI. The
Connector never sends `thread/start`, `thread/resume`, `turn/start`, interrupt,
approval decisions, tool calls or account/token operations. Metadata observation
does not load a missing context. Stopping the Connector must not stop the host.

The Connector has independent heartbeat and observation loops, bounded queues and
deadlines. It owns only its helper process and observer connection. A stalled
provider read cannot stall renewal. Shutdown stops renewal, records local journal
state, cancels/closes its own I/O and verifies its helper exit within five seconds;
the server lease expires naturally. It neither kills the Agent host nor claims a
confirmed backend revocation from a lost shutdown response. No auto-start service,
task scheduler, provider daemon installation or automatic host restart is added.

Proposed placement:

| Area | Responsibility |
| --- | --- |
| `domain/runtime_presence.py`, `runtime_integration.py`, `capability_manifest.py`, `capability_verification.py`, cohesive `domain/errors/` modules | Native immutable values, lifecycle/projection rules and finite failure vocabulary. No OS/provider/ORM/Pydantic dependency. |
| `services/contracts/runtime_client.py`, `runtime_integration.py`, `runtime_journal.py`, `runtime_presence_store.py`, `capability_store.py` | Narrow consuming capabilities; document cancellation, uncertainty, transactions and provenance. Reuse existing signer/transport semantics. |
| `services/models/` | Frozen strict bounded application commands/views; explicitly map native values. |
| `services/runtime_client.py`, `runtime_connector.py`, `runtime_presence.py`, `capabilities.py` | Client/journal state sequencing, independent observation scheduling, heartbeat admission and Owner capability use cases. No concrete provider imports or new Session factory. Split by cohesive responsibility. |
| `infrastructure/adapters/codex/` | Installed-schema compatibility, metadata-only protocol adapter and mapping to native observations. |
| `infrastructure/adapters/windows/` | Packaged finite native helper, DPAPI journal protection, CNG signing, Schannel transport and local socket implementation. |
| `integrations/runtime_connector.py` | Outer separately operated entry point; explicit private binding, concrete adapter selection and dependency injection. No dynamic adapter registry. |
| Existing `services/api/`, SQL repositories/models, Alembic, native Owner actions and Registry views | Explicit extension of current boundaries. |

`RuntimeIntegration.observe(binding)` returns a bounded native observation or an
Unavailable/Unknown result within five seconds; `close()` closes only the observer.
The Runtime signer returns public SPKI/signatures, never private bytes. Machine TLS
transport sends one immutable prepared request to the fixed Caddy origin, without
redirects/proxies/fallback. The journal loads/saves a versioned native attempt with
atomic expected-version replacement and exclusive process ownership. RFC 9421
prepare/apply remains in an outer codec, returning native byte/header values rather
than library objects. These are consuming contracts, not a universal adapter SDK.

The helper has a finite typed IPC surface over inherited anonymous pipes, bounded
messages and separate asynchronous provider/HTTPS cancellation. No arbitrary shell,
URL, filename, raw RPC or credential-store passthrough. Launch a pinned packaged
entry point with profiles disabled; the path may be an argument, secrets may not.
Reuse existing PowerShell/.NET APIs demonstrated in the fixtures; no .NET SDK,
machine-wide installation or Python WebSocket package is assumed. The supported
runtime versions and source hashes must be pinned and verified at implementation.

## 3. Exact integration binding and Codex observations

An Owner-approved integration binding belongs to one Runtime. It records its own
immutable `uid`, Runtime/Agent association, adapter ID/version, protocol-profile
hash, nonsecret configuration fingerprint, Owner-assigned environment UID and exact
opaque context ID. One current binding per Runtime; one current binding for the
same adapter/environment/context tuple. Multiple Runtimes of one Agent are allowed
with independently selected contexts, keys, journals and Sessions.

Private local bindings additionally select the fixed Caddy origin/audience, current
Machine/certificate/association, CNG key reference, certificate-store reference,
server CA, journal directory and exact local Agent socket. They remain outside Git.
The public fingerprint excludes secret material; no auth file is opened or hashed.
Manifest/adopted-revision references and ephemeral observations are excluded from
the binding fingerprint; changing a declaration alone must not invalidate a Session.
The backend stores public binding identity, never local paths or provider credentials.
The Connector requires the configured public binding to match the backend's current
binding; mismatch holds rather than choosing another thread/Runtime.

Binding changes use Owner authentication, native target confirmation and a fresh
exact-body grant. Under existing installation/Owner/Registry locks they close the
previous binding, invalidate the old Session/proofs and advance its Runtime fence,
then append the new binding and audit atomically. Preserve keys unless existing
lifecycle rules require revocation. Lost response uses an Owner operation receipt;
never blindly repeat a binding change. No global Connector Registry is introduced.

For the proposed Codex profile:

- An explicit protected local socket is supplied by the operator; never scan homes
  or attach to the existing desktop automatically. Native ClientWebSocket performs
  its HTTP upgrade over that local socket, with no TCP fallback. The CLI byte proxy
  is not treated as a JSONL RPC adapter. The [investigation](agent-registry-pass4-investigation.md#4-installed-codex-and-public-interface-evidence)
  records actual empty-host feasibility and close behavior.
- Initialize one observer connection with its own request-ID namespace. Poll only
  the exact configured context using `thread/read` with `includeTurns=false`, at
  most every 15 seconds. Use read-only loaded-ID checks if needed; do not enumerate
  private conversation bodies or depend on stored rollout files.
- `thread/status/changed` may accelerate observations when actually delivered, but
  never assume a metadata read subscribed the client. Correlate all notifications
  by exact context and connection generation. After loss/overflow, discard cached
  current claims and take a fresh snapshot. Unknown schema/version fails closed.
- Unrelated server requests are not approved or answered. Close the observer
  channel and report a sanitized incompatibility if an unexpected approval/tool
  request is routed to it. The independent Owner host remains the approval client.
- A connection-generation UUID changes on reconnect; verification using the old
  observation generation becomes stale. Socket ACLs/private directory binding
  protect the local channel within the trusted-local-agent model. This is not
  cryptographic attestation that a specific LLM is executing.

| Installed provider fact | Context availability | Operational report / provenance |
| --- | --- | --- |
| Exact thread loaded, `idle` | Local context available | Idle; adapter-observed. Does not prove model entitlement or future work success. |
| `active`, no waiting flag | Local context available | Busy; adapter-observed active turn, not useful-progress proof. |
| `active` with approval/user-input flag | Waiting for user | Awaiting input; preserve which flag was observed. Do not answer it. |
| `notLoaded` or absent thread | Unavailable | Unknown operation; do not resume it or call it Idle. |
| `systemError` | Unavailable | Unknown operation with a finite diagnostic. |
| Channel loss / timeout / malformed or ambiguous identity | Unknown or disconnected observation | Unknown operation; Connector may keep authenticating and reporting its own failure. |
| Goal status `paused`, a stalled turn, or no notifications | No additional execution evidence | Never infer Paused from these alone. Initial adapter reports unsupported/Unknown pause observation. |
| Owner stops the host during an approved test | Context becomes unavailable; external witness proves the stop | Connector continues heartbeats; EOF alone does not prove physical process exit. |

## 4. State model and projection

Connection is determined exclusively from current protected installation readiness,
exact active key/certificate/association/lifecycle, current fence, unterminated
Session and **fresh PG time before its current lease**. No client `connected` field
is accepted. Projection precedence: recovery/authority invalid -> Disconnected with
reason; otherwise valid lease -> Connected; otherwise an eligible open expired
Session -> Session expired; otherwise Disconnected. Neither a heartbeat diagnostic
counter nor historical observations can override that calculation.

Connector health is a provenance-bearing reported observation (healthy, degraded,
integration failure or unknown), with last accepted/fresh-until times. Agent context
availability is a separate observation (available, awaiting input, unavailable,
unknown). Transport disconnection ages both; it does not invent an Agent result.
Operational state is Idle, Busy, Awaiting input, Paused or Draining, plus an explicit
unknown/stale presentation when no supported current observation exists.

Samples carry an increasing per-Session observation sequence, sample UID, current
integration binding/generation, source (adapter-observed or Agent-reported), adapter
and environment fingerprint, finite diagnostic code and monotonic measured age.
Server acceptance time is authoritative. Proposed freshness is
`min(current_lease, accepted_at + max(0, 30 seconds - reported_sample_age))`.
Repeated cached sample IDs/sequences never refresh observation age. The reported
age is a trusted-adapter claim, not independent proof of external freshness. Client
wall-clock timestamps are descriptive only and never authorize a lease.

| Transition | Admission |
| --- | --- |
| Idle/Busy/Awaiting input/Paused -> another of those four | Fresh increasing sample, exact binding, recognized source evidence and provider support. Polling may skip intermediate states; do not require invented WorkAssignment transitions. |
| Any observed state -> unknown/stale | Missing, expired, incompatible or unsupported evidence. Preserve prior history; no fabricated Idle. |
| Any state -> Draining | Explicit current Owner draining intent, recorded by a fresh protected administrative operation. Preserve underlying execution observation separately. |
| Draining -> normal reporting | Only after explicit Owner clearance of that intent; a Runtime heartbeat cannot clear it. |
| Any state on suspension/revocation/migration/replacement | Participation becomes invalid through existing authority rules; old samples are historical, never a lifecycle override. |

No fixed Busy timer, automatic reassignment, task-progress inference, workflow or
role reservation change. In Pass 4, a Draining display explicitly identifies the
Owner's intent; the external host's acceptance of arbitrary user work is not
enforced. Future WorkAssignment admission will consume that intent without changing
its meaning. No Pause/Resume/Stop Agent button is implemented here.

## 5. Session receipt and renewable state

Keep `runtime_sessions` as the original immutable creation/replacement receipt,
including its original 60-second `lease_expires_at`, closure and exact fence.
Add a one-to-one `runtime_session_presence` record with independent UUID:

- Session UID (unique), exact Runtime/integration binding and authority epoch.
- Current authoritative lease expiry, last accepted heartbeat time, monotonic
  heartbeat sequence, latest accepted intent UID/result and last closed intent.
- Hash of the **same** existing 256-bit execution secret, initially copied in the
  Session-creation transaction. No raw secret in SQL; no new credential.
- Latest accepted typed observation and provenance, observation freshness deadline.

There is exactly one current-lease owner. Repository readers return original receipt
and effective current lease as distinct native values. All creation/replacement,
inspection, renewal and metadata/lifecycle consumers must use that shared projection.
The existing active-Session unique index and Runtime fence remain authoritative.
Renewal never advances the Session fence, changes key/binding or creates a Session.

Append after the actual Alembic head. Backfill existing Session presence from its
original expiry/hash without extending any deadline or reviving an expired Session.
If its hash is no longer available, fail closed; do not reconstruct credentials.
Session creation/replacement writes original receipt, presence state, operation
result, fence change and audit in the same existing transaction.

For a Runtime with a current integration, capture that integration UID immutably
on the Session operation when proposing it, return it in the challenge and require
the signed final request to echo it. Revalidate it at creation/replacement and all
later presence operations. A nullable extension preserves unbound legacy Pass 3
authentication/conformance, but an unbound Session cannot heartbeat or acquire a
binding implicitly. Owner binding creation/change invalidates prior pending/live
authority before admitting a newly bound Session. Do not turn an existing legacy
Session into a bound execution with a migration backfill or unsigned metadata.

The creation-operation verifier is still redacted after 24 hours; original operation
recovery after cutoff still returns its fixed 410 tombstone without a descriptor.
The Session-owned hash survives only while its Session remains eligible, including
work renewed past 24 hours. Redact it after expiry/closure/recovery; never revive it.
Current signed Session inspection uses that hash and returns original receipt plus
an explicit current-lease/sequence projection; it does **not** renew. A client with
a confirmed journal descriptor can therefore reconnect after 24 hours. A client
without that descriptor cannot bypass the operation-recovery cutoff.

Replacement proposals continue signing the original observed lease, but renewal
does not act as a version change to the proposed slot. Validate current Session UID,
fence, current live lease and Owner approval at final activation; remove the old
preparation equality check against a lease that can legitimately renew. Recovery
returns the original result deadline, never rewrites it to the renewed deadline.

## 6. Heartbeat wire and serialized transaction

Extend the existing RFC 9421/P-256 profile, signed raw-body Content-Digest, fixed
origin/audience, exact TLS-derived Machine witness and secret-bearing Authorization
header. Existing duplicate-field/framing/body limits remain. The observation body
is at most 4 KiB and the complete request stays below 16 KiB. Integers use exact
integer tokens through Python/native code; React displays safe decimal strings.

### 6.1 Routes and representations

| Route / purpose | Input and result |
| --- | --- |
| Existing `POST /runtime/v1/challenges`, `heartbeat` | Exact Runtime/key/Machine/cert/association/epoch/audience, original Session-operation UID, Session UID/fence, execution **verifier**, intent UID, expected heartbeat sequence and sample UID. Returns fresh nonce/challenge UID, issued/expiry, the same binding, expected/proposed heartbeat sequence and current lease. Does not renew or reserve a slot. |
| `POST /runtime/v1/heartbeats`, signed `heartbeat` | Echo that exact tuple/challenge, proposed sequence and typed observation; Authorization carries the original execution secret. Returns accepted intent/Session/fence/sequence, server acceptance time, resulting current lease, accepted sample UID and Owner draining intent. No original-receipt modification. |
| Existing challenge route, `heartbeat_recovery` | Same Session/execution binding, original heartbeat intent/sequence/sample identifiers; fresh independent recovery nonce. No lease renewal. |
| `POST /runtime/v1/heartbeats/recover`, signed `heartbeat_recovery` | Return the exact latest committed heartbeat receipt, or serialized `not_accepted`, or `superseded_receipt_unavailable`. Never creates a Session, renews a lease or attributes another intent's result to this attempt. |
| Existing `sessions/inspect`, current Session proof | Preserve original descriptor fields; add a separate current-lease/sequence view. Independent of the expired creation-operation verifier. No renewal. |

Proposed heartbeat request shape; named placeholders are public identifiers, not
an executable example or a private binding:

```json
{
  "purpose": "heartbeat",
  "runtime_uid": "<uuid>", "authentication_key_uid": "<uuid>",
  "machine_uid": "<uuid>", "machine_certificate_uid": "<uuid>",
  "association_uid": "<uuid>", "authority_epoch": 1,
  "audience": "<fixed-installation-audience>",
  "operation_uid": "<original-session-operation-uuid>",
  "session_uid": "<uuid>", "session_fence": {"authority_epoch": 1, "counter": 1},
  "integration_uid": "<current-binding-uuid>",
  "intent_uid": "<heartbeat-attempt-uuid>", "challenge_uid": "<uuid>",
  "expected_sequence": 0, "proposed_sequence": 1,
  "observation": {
    "sample_uid": "<uuid>", "sequence": 1, "age_ms": 0,
    "context_generation_uid": "<uuid>",
    "connector_health": "healthy", "context_availability": "available",
    "operational_state": "idle", "source": "adapter_observed",
    "adapter_version": "<pinned-version>", "environment_fingerprint": "<sha256>",
    "manifest_revision_uid": null, "diagnostic_code": null
  }
}
```

No `connected`, permission, role, assignment or progress-completion field. A nullable
manifest reference avoids making manifest setup an authentication bootstrap cycle.
The operator supplies an adopted public manifest/revision reference separately;
the Connector never treats a newly published declaration as self-verified support.
UID/algorithm/digest canonicalization follows the existing profile. Observation
enums, hashes, required nullable fields and unknown-key rejection are explicit in
the new frozen service models; no provider payload or free-text diagnostic is stored.

### 6.2 Proof storage and bounds

Use `runtime_presence_challenges`, a bounded current proof cache tied to the exact
Session/integration/purpose/intent/sequence. UUIDs and nonce hashes are never reused.
Allow at most four outstanding proofs per Runtime/certificate and 256 globally,
including existing Pass 3 proofs. Expiry is at most 60 seconds and is shortened by
current Session lease/certificate expiry. Issuance alone never consumes another
live challenge or changes operational authority.

Preserve combined 30-per-certificate / 120-global rolling-minute issuance limits.
Implement bounded `runtime_proof_admission` rows (one global, one per known
certificate) with bounded timestamp windows under the existing Registry lock.
Count old and new purposes together; do not reset the budget on process restart or
replace a rolling window with an easier fixed-minute boundary. No row per heartbeat
is retained for rate accounting. Capacity remains finite and is reported honestly;
changing these inherited limits requires review, not silent scaling assumptions.

Consumed/expired presence proofs can be pruned in bounded batches without retaining
an append-only challenge history. Historical Pass 3 proof/operation references and
retention guards remain intact. Reusing the standard envelope/one-use nonce rules
is not permission to make every pulse an immutable audit event.

### 6.3 Final transaction

Verify RFC signatures outside SQL after preliminary public-material reads finish.
In the final shared transaction:

1. Validate current protected installation and acquire its existing shared admission
   lock, then Registry serialization. Preserve Owner-before-Registry ordering for
   concurrent administrative operations; no provider or native I/O under SQL locks.
2. Lock exact integration, Agent/Runtime/Machine, key/certificate/association,
   original Session/current presence and the request's challenge. Revalidate every
   identity, epoch, fence and public key used for verification.
3. Sample `clock_timestamp()` **after all relevant lock waits**. Require a current
   unexpired Session/certificate/nonce and exact expected/proposed sequence. Reject
   a regressed clock relative to last acceptance; never substitute client time.
4. Validate observation provenance/binding/sequence and consume the nonce once.
   Update current lease to that sampled time + 60 seconds, heartbeat sequence/time,
   bounded exact result and current observation atomically. Repeated cached samples
   cannot gain freshness. SQL checks/conditional updates enforce monotonic sequence,
   unchanged binding and no renewal from an already expired/terminated Session.
5. Append an observation-history item only for a meaningful accepted state change,
   not every pulse. Preserve atomicity with this update; failure rolls it all back.
   No per-heartbeat application audit. Return only a committed result.

Heartbeat vs replacement/migration/suspension/revocation serializes through the same
Registry/authority graph. A renewal that wins first may extend the same live slot;
the later authority change still invalidates it. If the authority change wins first,
the old heartbeat fails. A lock wait crossing lease expiry cannot renew it.

### 6.4 Lost acknowledgements

The client permits one in-flight heartbeat intent per execution, journaled before
submission. On timeout/cancellation/unknown commit, hold that intent and use fresh
signed heartbeat recovery; do not resend the mutation or allocate another intent.
The recovery transaction serializes against submission. If the latest receipt
matches, return its original acceptance time/resulting expiry without renewal.
Otherwise a verified recovery can invalidate all unused proofs for that exact
intent, record its closed/nonaccepted result, and return `not_accepted`; a delayed
old proof then cannot commit. Challenge issuance alone cannot perform that closure.

If another accepted sequence displaced the bounded receipt, return
`superseded_receipt_unavailable`, not a fabricated original success. Reconcile
current Session state and hold ambiguous local ownership. Retain the latest accepted
receipt and closed intent independently; never overwrite a success with an unrelated
failure. Exact semantics/sample identity must match on recovery. Expired/invalid
Sessions cannot renew or regain authority through recovery. Explicit creation or
Owner-approved replacement still uses Pass 3 rules; there is no automatic takeover.

## 7. Protected journal and restart

One private directory per Runtime/Machine binding, exclusive non-shareable writer
lock held for the process lifetime. Versioned records carry installation/epoch,
Runtime/key/cert/association/integration binding, journal revision, original
enrollment/creation/replacement operation, exact execution identity, original
receipt, current-lease observation and unresolved heartbeat identity/sequence.
Journal states explicitly distinguish initial/incomplete enrollment, prepared and
uncertain creation, confirmed Session, replacement preparation/activation/confirmation,
expired, revoked and terminal failure. Writes use expected-version checks, a
same-directory temporary file, durable flush and atomic replacement/readback.
Startup never discards an uncertain state because a file is inconvenient to parse.

On Windows encrypt the entire sensitive journal payload with current-user DPAPI,
UI forbidden, binding-specific entropy and an owner-only NTFS ACL. Reject links,
reparse points, wrong owner/ACL, invalid version, binding/epoch mismatch, corrupt
ciphertext and competing lock acquisition. No LocalMachine-wide DPAPI scope,
plaintext secret, provider credential or private signing/TLS key in a journal.
Keys remain CNG/certificate-store handles. No mandatory password manager or new
Windows login. This reduces accidental exposure, not same-user-agent/admin access.
Copies/rollback of all local trust anchors are not independently detected.

Before a mutating request, atomically preserve its exact identity and execution
secret; commit a received result before treating it as confirmed. Recovery first:
an uncertain creation/replacement uses the original Pass 3 operation/key/secret;
a confirmed Session uses signed current inspection, then resolves any uncertain
heartbeat. Neither inspection nor operation recovery renews. If the journal/secret
is missing, corrupt, bound elsewhere or beyond usable recovery, hold and require
an explicit operator action; never guess a new execution or silently displace one.
The heartbeat loop is independent of Busy duration. OS sleep or a restart longer
than the lease expires the Session; returning from sleep does not revive it.

Linux backend/wire conformance remains supported. A persistent Linux Connector
requires its own accepted protected-secret mechanism and real custody tests; do not
substitute a plaintext 0600 execution-secret file or reuse GitHub's Bao adapter.
No Linux/macOS production custody or hardware assurance is claimed by this design.

## 8. Manifests, revisions and verification

Initial publication is Owner-controlled (D4). Both Agent and Runtime manifests use
format version 1, independent of Runtime wire protocol version. A document contains
up to 64 unique bounded capability names/descriptions, implementation source
(Agent, adapter or Owner declaration) and optional adapter identity. It contains no
credentials, scripts, arbitrary executable configuration or permissions. Bound the
document to 32 KiB. Illustrative general capabilities may be declared; the initial
verified adapter vocabulary is limited to context observation, authenticated
heartbeat and Session recovery. Messaging/assignment names can remain unverified
declarations but create no implementation or authorization.

Every publication creates an immutable UUID revision, aggregate-local increasing
revision number, format version, validated document/digest, actual publishing
authority/provenance, recorded time and Owner operation UID. Compare the expected
current revision under Registry serialization; stale writers get a conflict and
must review the new head. No revision UPDATE/DELETE. Retain old revisions even when
a declaration is removed. Agent-level evidence never implies every Runtime has
that capability. A heartbeat reports an adopted revision/digest; mismatch is shown
as a mismatch and cannot change the Owner-published head or renew verification.

Proposed persistence:

| Record | Meaning and constraints |
| --- | --- |
| `runtime_integrations` | Immutable public binding revisions, Owner operation UID, closure; unique open binding per Runtime and per adapter/environment/context. |
| `runtime_session_presence` | One exact current-lease owner per Session; monotonic sequence, original execution hash and bounded current receipt/sample. |
| `runtime_presence_challenges` | Bounded replaceable one-use proof cache; exact tuple/purpose/intent; no permanent heartbeat log. |
| `runtime_proof_admission` | Bounded rolling issuance windows for installation/global and registered certificate scopes. |
| `runtime_observations` | Bounded meaningful state changes, server/sample times, exact binding/source and sanitized reason; proposed 256/Runtime and seven-day ceiling. |
| `capability_manifests` | One aggregate per Agent or Runtime, current revision pointer/high-water/confirmed epoch. Explicit Agent FK and optional Runtime FK with exact parent constraint. |
| `capability_manifest_revisions` | Immutable content/provenance; FK to aggregate; unique aggregate/revision number and Owner operation UID; current pointer must name that aggregate's revision. |
| `capability_verifications` | Immutable result and evidence for an exact declared capability/revision/subject/environment/authority generation. |

Each persistent record has its own application-generated UUID `uid`; scope/natural
uniqueness is separate. These tables implement concrete requirements, not a new
history, activity, universal capability or Connector framework. SQL enforces exact
parent/revision membership, immutable identities/content, stable partial indexes,
FKs and one-way transitions. Application native rules also validate them. No
time-dependent partial indexes, schema creation at startup or second runtime store.
Only operational cache/history tables receive narrowly bounded pruning privileges;
application audit, manifest/evidence and authority history cannot be deleted by
the runtime role. New repositories share the existing injected SQLAlchemy Session.

Verification evidence records Agent UID, optional exact Runtime UID, capability,
manifest revision, result (passed/failed/unsupported/inconclusive), method/profile,
actual implementation source, adapter/version/schema hash, environment/configuration
and context-generation identity, originating key/cert/association/epoch where
applicable, evidence reference/digest, verifier, tested time and recorded time.
The backend derives the Owner identity from the authenticated write; a Runtime
cannot supply it or mark itself verified. Evidence references are opaque approved
artifact references, never server-fetched URLs or arbitrary filesystem reads.

Current applicability is a projection: current/reconfirmed manifest, latest result
for that exact capability and environment, passed supported verification profile,
matching binding/epoch/context generation and nonexpired tested-time ceiling.
A newer failure/unsupported result cannot leave an older pass green. A different
revision/adapter/environment or exceptional recovery makes old evidence stale;
history remains intact. Heartbeats and metadata reads do not refresh tested time.
Report Owner-attested evidence honestly, including whether an artifact digest was
Owner supplied or independently measured. A structural or adapter conformance pass
never becomes Agent-confirmed behavior. Verification grants no permission and does
not authorize a new provider or Project operation.

## 9. Owner API, UI and audit

Extend finite Owner/native routes with integration binding/history, participation
intent, presence details, manifest/revision history and verification evidence.
Extend the existing exact-route body limits to 32 KiB for manifest publication,
including the native broker and Owner admission; retain the default 4 KiB elsewhere.
Administrative POSTs use existing current Owner Session, CSRF, native consequential
target display, exact-body fresh grant, final post-lock revalidation and same-scope
audit. Show Runtime/Agent/context/binding, manifest digest/revision or evidence
scope before confirmation. Public operation IDs allow read-only reconciliation of
lost responses; extend the typed native result for these new writes rather than
reposting. Do not expose the Owner bearer or execution secret to the WebView.

GETs stay nonrenewing/read-only/no-store. Owner public routes proposed:

- `/api/runtimes/{uid}/integration` and `/integration-history`;
- `/api/runtimes/{uid}/presence` and `/observations`;
- `/api/runtimes/{uid}/participation-mode` (POST normal/draining only);
- `/api/agents/{uid}/capability-manifest` and the equivalent Runtime route;
- `/api/capability-manifests/{uid}/revisions`;
- `/api/capability-manifest-revisions/{uid}/verifications`;
- exact public operation-receipt GETs for integration/manifest/evidence writes.

Use typed UUID/native actions, bounded histories (128/page with explicit cursors
if needed), no arbitrary-path native API. Retain current navigation. Agent detail
shows identity/lifecycle and general declarations/evidence; Runtime detail separately
shows connection, lease, Connector health, context availability, operation/source,
accepted heartbeat, observation freshness, adapter/environment and adopted versus
published manifest. Label unknown, stale, unsupported and historically verified
states explicitly. Stop UI countdowns at the last server-supplied validity bound;
when the read deadline passes show unavailable until a fresh GET, not an assumed
Connected state from a cached boolean. No availability-based sorting/routing of work.

Audit integration changes, draining intent, manifest publication and verification
attestation with their state changes. Existing lifecycle/key/Session audit remains.
No audit event per heartbeat; denial sampling stays bounded and separate from rolled
back work. Operational history/evidence are not a second audit subsystem. Diagnostic
codes are finite and never contain raw RPC messages, prompts, tool data, secrets,
signature bases or private local configuration.

## 10. Lifecycle and restoration

Suspension/retirement/revocation/association closure/migration/Session replacement
continue through existing authoritative code. They immediately prevent renewal
and stale inspection on established TLS as well as new requests. Redact/close
current presence authentication material and invalidate presence proofs in the
same transaction or deny it synchronously from the current authority join; no
background process is relied on to close an admission window. Reactivation never
revives a Session. Normal backend restart does not advance the Owner epoch or
extend a lease; persisted last-accepted times may be displayed only with their
remaining validity and provenance.

Extend the **public trust inventory schema to version 2**, atomically across
backend models/reader/export, private native operator, digest receipt and tests.
Keep protected Owner control/epoch and paper authority unchanged. Add bounded
manifest aggregate/subject identities, current revision UID/digest and revision
high-water summaries to the existing current capture. Bound the entire export
to the existing 4 MiB/16,384 entries; include summaries in the count, never truncate.
Do not export journal secrets, proof hashes, provider credentials or raw evidence.

Exceptional recovery, with or without a database restore, keeps all Pass 3 blanket
retirement behavior. Before external ready state, also invalidate current presence
proofs/hashes and integration admission, mark observations historical and require
manifest-head reconfirmation in the new Owner epoch. All prior verification
applicability becomes stale; no historical pass is automatically promoted.
Restore does not need to invent the current Agent process's status.

Preserve restored manifest/evidence content. Use current capture high-water values
to avoid reusing known lost revision numbers. Record missing post-backup revision
UID/digest/high-water gaps on the immutable recovery receipt; do not fabricate the
lost content or pretend backup history is complete. Owner reconfirmation publishes
a new UUID revision above that high-water and requires new evidence. Record actual
missing identities/gaps without treating them as current declarations.

Version-1 capture is not sufficient to authorize recovery after Pass 4 capability
state exists. Do not silently upgrade an old capture by assuming it was empty.
Upgrade the operator and prepare current version-2 capture before replacement;
an installation already held with insufficient capture requires the existing
separately reviewed all-writers-stopped recovery plan. Preserve bounded fail-closed
first-request/restart behavior while capture/reconciliation is incomplete.

## 11. Threats, limits and implementation readiness

| Threat/failure | Required response |
| --- | --- |
| Spoofed identity headers/direct Owner listener | Existing Caddy Machine witness and pinned upstream; Runtime routes stay isolated. |
| Replay, duplicate, wrong key/secret/fence/context or expired proof | Strict RFC/body binding, one-use nonce, exact current graph and monotonic sequence; no lease change. |
| Lock wait passes expiry / heartbeat races takeover | Final PG clock and serialization; deny expired/obsolete execution. |
| Lost response or process crash | Protected exact journal, serialized result recovery, no silent mutation retry. |
| Busy/hung provider blocks observer | Independent bounded observation/heartbeat; report Unknown without claiming work progress. |
| Stolen ordinary journal file | DPAPI + ACL + binding; no plaintext credential/key export. Same-user/admin compromise is outside the isolation claim. |
| Provider upgrade/schema drift or swapped context | Version/hash/context binding hold; explicit Owner rebind and fresh evidence. |
| Forged self-reported capabilities | Declaration/provenance only; only Owner attestation can yield accepted verification, never permissions. |
| Old restored presence or green evidence | First-request recovery gate, epoch retirement, stale applicability/reconfirmation and high-water gaps. |
| Traffic/storage growth | Existing combined proof budgets, bounded cache/window/change history, no pulse audit or extra service. |

Implementation may begin only after D1–D5 are approved/resolved and Craig releases
the Issue. Prefer one coherent implementation PR with five internal slices named
in the [handoff](agent-registry-pass4-handoff.md#3-dependency-ordered-implementation).
Stop at a material protocol/platform failure rather than adding a TCP fallback,
new account, alternative custody store or Agent execution feature.

Actual integration acceptance still needs a concrete Owner-approved target and
bounded Agent activity. The investigation proved no model access, live enrollment,
working context, Dot integration or production readiness. Existing Pass 1/3
acceptance limitations remain; this is a design, not an implementation result.

### Owner question coverage

The assignment's questions 1–6 are answered by sections 2–3; 7–11 by section 3;
12–17 by sections 5–6; 18 by section 7; 19–23 by section 4; 24–31 by section 8;
32–34 by sections 6/8; 35–37 by section 10; 38–40 by section 9. Material policy
choices are explicitly isolated in D1–D5 rather than delegated implicitly to Dot.
