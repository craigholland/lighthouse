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
| D1 | Platform-neutral Connector core and consuming signer/transport/journal/observation contracts; Windows CNG/Schannel/DPAPI and local-socket helper as the first concrete profile. Preserve the accepted separate Owner-operated App Server context. Linux custody is a separately tested future implementation, with concrete candidates below. | Context choice accepted. Topology, helper packaging and Windows-first delivery remain proposed; no Windows-only application contract, new account/session or mandatory commercial service. |
| D2 | Keep fresh RFC 9421 heartbeat challenges with **dedicated** issuance/signature/cache admission, preserving all Pass 3 limits for their existing operations. Proposed sizing target: 100 concurrent Runtimes, including 100 sharing a certificate, with 50% issuance/recovery headroom. Preserve current lease/verifier and immutable original receipts. | Approve the separate traffic class and sizing target, not a claim of measured throughput. See §6 for calculations, alternatives and overload consequences. |
| D3 | Formally separate observed `OperationalState` (Idle/Busy/Awaiting input/Paused/Unknown) from Owner-only `ParticipationMode` (Normal/Draining). Busy means observed execution in the selected context; WorkAssignment state remains independent future work. | Proposed explicit amendment to v2.3, not an implicit reinterpretation. Draining never controls external manual work or releases role occupancy. |
| D4 | Explicit integration versus Agent capability claims. Owner publishes manifests and accepts identified verification results; adapters supply bounded observations/proposed declarations and test tools produce evidence. Store producer, verifier and attesting Owner as separate facts. | Approve this publication/acceptance authority and small initial verification vocabulary. No self-publication, self-attestation, generic verification engine or permissions. |
| D5 | Retain proposed 30-second observation freshness and bounded 256/seven-day change history. Replace universal 24-hour verification expiry with method-specific change-driven applicability; time limits only when a named profile justifies them. | Approve the initial verification profiles/invalidation policy in §8. No automatic refresh by heartbeat, and no permanent green Agent-competence badge. |

Unchanged approved timing: heartbeat every **15 seconds**, authoritative lease
**60 seconds**, **four** missed heartbeats diagnostic only, **no fixed Busy limit**.
Approval of these documents alone does not authorize a live operation or release
Dot. The Issue needs an explicit implementation release tied to the documentation SHA.

## 2. Components and ownership

```mermaid
flowchart LR
  O[Owner-operated Codex TUI] --> A[Independent Codex App Server]
  C[Platform-neutral Connector core] --> I[Codex observation adapter]
  I -->|read-only metadata via local control socket| A
  C --> J[Protected local attempt journal]
  C --> W[Selected platform custody and transport]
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
| Future `infrastructure/adapters/linux/` | Separately accepted native custody/transport/local socket implementations of the same consuming contracts; no production adapter required in Pass 4. |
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

### 2.1 D1 — portability, alternatives and support boundary (proposed)

**Concern and evidence.** The first topology obscured the distinction between a
Windows implementation and a Windows-only contract. Pass 3's client contract
already accepts native public bytes, immutable requests and sanitized results;
it does not require CNG handles, PowerShell objects or DPAPI ciphertext inward.
The previous disposable Windows probes demonstrated the native local socket and
DPAPI, not production packaging or Linux custody. No new Agent host was started
for this review. Backend Linux/PG and Linux wire evidence are separate from a
persistent Linux Connector or a Linux desktop UI.

Keep **two orthogonal choices** at composition: provider observation (initially
Codex) and platform custody/transport (initially Windows). The Codex adapter owns
schema/status translation; it consumes local byte-channel operations supplied by
the platform adapter. The neutral Connector owns sequencing and journal states.
Application contracts expose signing/public-key operations, verified Machine TLS,
deadline/cancellation, secret protection and atomic journal operations, without
OS paths, handles, certificate-store names, D-Bus or .NET types. Private outer
configuration selects references and a platform profile explicitly. Never discover
or downgrade custody automatically. PostgreSQL remains server authority; the local
journal only preserves an execution attempt, never grants a Session.

| Platform/surface | Delivery/support claim | Custody/transport boundary and limit |
| --- | --- | --- |
| KEVEN Windows | Initial development and intended first actual Codex integration, after G2 approval | User-scoped non-exportable CNG signing, certificate-store/Schannel Machine TLS, DPAPI journal plus ACLs. Existing account/logon session unchanged; no hostile same-user isolation or TPM claim. |
| Linux backend | Existing container/backend and actual PG/wire conformance | No Windows helper in backend image, services or domain. Does not prove Linux Connector custody or GUI. |
| Windows Connector | Initial production implementation target, not yet implemented/accepted | Pinned Python + PowerShell/.NET runtime helper. Actual packaged custody, cancellation and fixed-origin checks remain G1/G2 evidence. |
| Linux desktop Connector | Intended future supported platform; not delivered in Pass 4 | Candidate: encrypted software keys/journal with a wrapping secret held by an explicitly selected Secret Service implementation; verified native TLS using the selected Machine credential. Must verify encrypted-at-rest storage, unlock/lock behavior and same-user exposure on the actual distribution. |
| Headless Linux Connector | Intended future profile; separately designed/tested | Candidate: systemd encrypted credentials protected by TPM2 and/or the host credential key, with memory-backed scoped delivery. Signing/TLS software keys remain accessible to the authorized process. TPM/PKCS#11 signing plus TLS integration is an alternative requiring its own provider/compatibility evidence. |
| macOS/other platforms | Architectural extension point only | Native signing, TLS and protected journal implementations plus actual platform acceptance required. No promise of shipping support from a Protocol alone. |

Linux candidates protect the Runtime signing key, the distinct Machine TLS key,
execution secret and journal-encryption key separately by purpose and binding.
Encrypted PKCS#8 and authenticated journal encryption can use existing maintained
cryptography facilities; master/wrapping secrets cannot sit beside ciphertext in
ordinary plaintext files. Secret Service is a secret-storage API, **not a signing
API**, and a desktop service may need interactive unlock. An implementation must
not assume its at-rest policy from API availability alone.
[Secret Service specification](https://specifications.freedesktop.org/secret-service/latest-single/).

Headless encrypted credentials provide a concrete noncommercial candidate without
a desktop keyring. systemd documents TPM/host-key protection and scoped memory-backed
delivery, with actual guarantees dependent on host permissions/configuration.
This is neither a required new service for Pass 4 nor a claim of non-exportable
signing. A future TLS adapter must demonstrate how its TLS stack consumes the key
without an ordinary persistent decrypted PEM; a scoped volatile credential file
and hardware-backed handle have different assurances.
[systemd credentials](https://systemd.io/CREDENTIALS/).
All Linux profiles need operating-user ownership, 0700 directories/0600 ciphertext,
exclusive locks, no symlink following, core-dump/log hygiene and bounded cleanup.
Filesystem permissions complement encryption; a plain 0600 private key is **only
the earlier disposable software-key conformance fixture**, not equivalent production
custody. This explicitly narrows the Pass 3 brief's Linux filesystem option for
future persistent Connectors; it does not retract its test evidence or authorize
a Linux implementation. Root and trusted same-user processes remain outside
containment guarantees. Loss of custody/unlock holds the client; no Bao/GitHub-store
reuse, automatic plaintext fallback, subscription or new Windows login.

**Alternatives/tradeoffs.** Direct Python native bindings could eliminate helper IPC
but would add Windows FFI/library and socket work; Python here has no `AF_UNIX`.
A compiled .NET executable could simplify startup but adds binary production and
release work. Recommend the already demonstrated PowerShell-hosted .NET boundary
for this increment. `Add-Type` supports in-memory compilation/PInvoke using the
PowerShell runtime; a machine-wide .NET SDK is not a runtime prerequisite.
[Microsoft Add-Type documentation](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/add-type).
The dependency is still real: do not assume Windows PowerShell 5.1 supplies the
tested APIs. Pin the tested PowerShell 7/.NET profile and tracked helper source
hash with a finite IPC version; launch the selected binary with profiles disabled,
verify helper digest/handshake and reject mismatch. No downloaded/generated remote
code or runtime package installation. Native classes compile in memory only.
If actual APIs require different packaging, stop for review instead of silently
installing an SDK or ecosystem.

G1 must test the packaged Windows path, native boundary cancellation, IPC/version
mismatch, CNG export denial, Schannel negative controls and DPAPI restart/tamper
behavior. Upgrades are explicit pinned source/runtime/schema changes with these
checks repeated; known limitations are declared by the adapter, not fabricated
as support. OS-specific assurance metadata stays descriptive. **Craig decision:**
approve this Windows-first delivery and helper profile while retaining the neutral
contracts; Linux/macOS implementation and custody acceptance stay separately gated.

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
Operational state is **Idle, Busy, Awaiting input, Paused or Unknown**. Stale is an
applicability label on a historical observation, not a provider execution state.
**ParticipationMode is separately Normal or Draining**, controlled only by Owner.

An envelope carries an increasing per-Session observation sequence/sample UID and
current integration binding/generation, adapter and environment fingerprint. Each
dimension within it carries its own sample UID/sequence, source (adapter-observed
or Agent-reported), finite diagnostic code and monotonic measured age.
Server acceptance time is authoritative. Proposed freshness is
`min(current_lease, accepted_at + max(0, 30 seconds - reported_sample_age))`.
Repeated cached sample IDs/sequences never refresh observation age. The reported
age is a trusted-adapter claim, not independent proof of external freshness. Client
wall-clock timestamps are descriptive only and never authorize a lease.

| Transition | Admission |
| --- | --- |
| Idle/Busy/Awaiting input/Paused/Unknown -> another observed value | Fresh increasing sample, exact binding, recognized source evidence and provider support. Polling may skip intermediate states; no invented WorkAssignment transitions. |
| Any observation -> Unknown/stale presentation | Missing, expired, incompatible or unsupported evidence. Preserve prior history; no fabricated Idle and no change to ParticipationMode. |
| Normal -> Draining | Explicit current Owner operation, fresh exact-body grant, version comparison and atomic audit; legal for any observed/connection state. |
| Draining -> Normal | Explicit current Owner clearance by the same protected path, never a heartbeat, new Session or becoming Idle. |
| Suspension/revocation/migration/replacement | Current authority rules deny participation or require fresh authentication. Neither direction changes ParticipationMode implicitly. |

### 4.1 D3 — specification clarification and enforcement (proposed)

**Concern/evidence.** v2.3 §10.1 lists Draining alongside execution states and
defines Busy/Idle relative to WorkAssignment; §10.7 and §11.9 preserve role occupancy.
There is no implemented OperationalState enum/API or WorkAssignment store in Pass 3,
so no live operational-state consumer needs a compatibility alias. Existing
lifecycle and Session APIs remain unchanged. A heartbeat cannot substantiate an
Owner instruction or a nonexistent work record.

Recommend an **explicit specification amendment on Craig's approval**: §10.1 gains
the independent ParticipationMode dimension; remove Draining from OperationalState.
Define Busy as observed execution in the selected Agent context, and Idle as no
currently observed execution there. §10.6 preserves source/validation; §10.7 defines
Owner-requested no-new-Lighthouse-work participation. Update the related summaries
and acceptance wording (§3.3.4, §11.9, §22.6, §24.8 and final model) consistently.
This design proposes those exact semantics; it does **not** edit the approved
specification or claim they are already approved. The eventual handoff must identify
the approved amendment before implementing the new API.

Keeping a Draining enum alias would perpetuate contradictory Runtime/Owner writers.
Keeping work-specific Busy while adding a near-identical execution enum would add
two competing UI labels before work exists. Recommend one observation vocabulary
with explicit provenance, alongside future independent WorkAssignment state. This
is a scoped expansion of Busy's meaning, not evidence of work admission, useful
progress, competence, or a future assignment's In-progress state. No maximum Busy
duration or automatic reassignment follows.

| Observed operation | Participation mode | Owner-facing meaning |
| --- | --- | --- |
| Idle | Normal | No execution observed; eligible only for future independently authorized admission, never a readiness guarantee. |
| Busy | Normal | Execution observed; no Lighthouse WorkAssignment asserted. |
| Busy | Draining | Execution observed; Owner requests no new Lighthouse work. External manual work can continue/start. |
| Idle | Draining | No execution observed; Owner clearance still required for new Lighthouse work. |
| Unknown/stale | Draining | Agent condition unknown; participation restriction remains. |

All combinations are valid observations/intent. Connection, lifecycle, Connector
health, context availability and future WorkAssignment state remain independent.
An Agent report is labelled `agent_reported`; direct provider facts `adapter_observed`;
any mapping/inference identifies its version/evidence. Owner intent carries its
authenticated operation identity. Backend-enforced connection derives from authority
and lease, not from any report. No unsupported initial Codex `Paused` inference.

Store ParticipationMode on the Runtime's authoritative current metadata, with a
version and last Owner operation/time; new/legacy rows default Normal only during
the reviewed first migration. Audit changes. Mode survives ordinary restart,
rebind, new Session, suspension/reactivation and recovery as described in §10.
Draining allows heartbeat, inspection and existing authentication controls; it
does not suspend or close identity/association/Session or reserve/release a role.
Before Pass 5 there is no occupancy to mutate. Pass 5 must preserve the explicit
rule that only RoleAssignment closure/reassignment releases occupancy.

Pass 4 enforces **who may change mode**, not external Agent work admission, and
implements no work-delivery path. Show two independent UI badges, e.g. `Busy ·
Participation: Draining (Owner requested; external Agent work is not controlled)`.
The future Communication Core must atomically recheck current Normal mode, Session,
fence, lifecycle and RoleAssignment at new WorkAssignment admission/delivery; a
cached dispatch decision is insufficient. Existing authorized work follows its
future work policy; draining alone is not a cancellation or message prohibition.
No Pause/Resume/Stop Agent control is added. **Craig decision:** approve the split
and this explicit Busy/specification clarification; otherwise return for a bounded
alternative rather than letting Dot choose an implicit compatibility policy.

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
    "sample_uid": "<uuid>", "sequence": 1,
    "context_generation_uid": "<uuid>",
    "connector_health": {
      "sample_uid": "<uuid>", "sequence": 1, "age_ms": 0,
      "value": "healthy", "source": "adapter_observed", "diagnostic_code": null
    },
    "context_availability": {
      "sample_uid": "<uuid>", "sequence": 1, "age_ms": 0,
      "value": "available", "source": "adapter_observed", "diagnostic_code": null
    },
    "operational_state": {
      "sample_uid": "<uuid>", "sequence": 1, "age_ms": 0,
      "value": "idle", "source": "adapter_observed", "diagnostic_code": null
    },
    "adapter_version": "<pinned-version>", "environment_fingerprint": "<sha256>",
    "manifest_revision_uid": null,
    "capability_proposals": [], "technical_reports": []
  }
}
```

No `connected`, permission, role, assignment or progress-completion field. A nullable
manifest reference avoids making manifest setup an authentication bootstrap cycle.
The two capability arrays contain at most eight entries combined, within 4 KiB,
using typed claim-kind/name/source/version/digest and finite result fields; no
scripts, raw evidence, permission fields or Owner/verifier identity claims.
The operator supplies an adopted public manifest/revision reference separately;
the Connector never treats a newly published declaration as self-verified support.
UID/algorithm/digest canonicalization follows the existing profile. Observation
enums, hashes, required nullable fields and unknown-key rejection are explicit in
the new frozen service models; no provider payload or free-text diagnostic is stored.

### 6.2 D2 — capacity, alternatives and bounded admission (proposed)

**Original concern and source findings.** The previous design shared issuance
budgets; that cannot support the requested growth. Pass 3 actually implements:

- `RuntimeSessions.issue_challenge()` and `RuntimeEnrollment.challenge()` both call
  `SqlRuntimeSessionStore.challenge_counts()`. All existing purposes share the
  historical challenge table and **30/certificate/minute, 120/global/minute**.
  SQL counts `issued_at > fresh_now - 1 minute`, regardless of consumption, and
  separately counts open unexpired proofs. Registry serialization protects admission.
- Open proofs are **four per Runtime/certificate pair**, not four per Machine or
  four per certificate globally; **256 installation-wide**. Rotation/enrollment and
  Session/recovery/inspection share those slots. Consumed proofs free an outstanding
  slot, but still count toward that minute's issuance. Expired rows remain history.
- `_ProofRate` in `runtime_session_api.py` is a locked monotonic deque with certificate
  counts, **60/certificate/minute, 240/global/minute**, before signature verification.
  It also admits enrollment submissions and certificate probes. Challenge issuance
  normally bypasses this HTTP counter, except certificate probes. Thus these are
  broad attempt limits, not just successful-signature counts. They reset on backend
  restart; durable consumed nonces still cannot replay. The separate denial-audit
  sampler is 2/certificate and 24/global per minute.
- Signatures/digests, original execution secret, exact current key/cert/association,
  purpose/nonce and final post-lock time/fence checks are independent controls.
  Separating budgets changes traffic admission, not any of those checks.

At four pulses/minute, the old theoretical ceiling is `floor(30/4)=7` on one
certificate, `floor(120/4)=30` installation-wide. Attempt ceilings alone would be
15 and 60 respectively. Neither ceiling reserves recovery/inspection/enrollment.
For other issuance demand `L` and extra recovery fraction `p`, the constraint is
`4*N*(1+p) + L <= budget` **at both scopes**. Signature attempts have their own
analogous constraint, including rejected proofs. This is a rolling-window bound,
not an average that permits an arbitrarily large burst.

| Concurrent Runtimes | Heartbeat challenges and valid signatures/min, each | Old 120 global issuance remaining | Old 30 issuance remaining if all share one certificate | Old 60/cert; 240/global attempt allowance remaining |
| --- | ---: | ---: | ---: | ---: |
| 1 | 4 | 116 | 26 | 56; 236 |
| 5 | 20 | 100 | 10 | 40; 220 |
| 10 | 40 | 80 | -10 | 20; 200 |
| 25 | 100 | 20 | -70 | -40; 140 |
| 50 | 200 | -80 | -170 | -140; 40 |
| 100 | 400 | -280 | -370 | -340; -160 |

Negative allowance means the deployment cannot sustain every pulse under that
budget even with no other operations. Example: five sharing a certificate leave
only ten issue slots/minute; one recovery per Runtime uses five of those. Twenty-five
on distinct certificates leave twenty global issue slots, so a single recovery
per Runtime in that minute already exceeds 120. Ten on each of five certificates
fails both the per-certificate issuance budget and the 50-Runtime global budget.

| Alternative | Security/replay/revocation/concurrency | Recovery, writes, scalability and contract tradeoff |
| --- | --- | --- |
| A — separate heartbeat class, fresh nonce per pulse | Same RFC profile, one-use cache, exact Session/secret/fence and current lifecycle checks. Separate finite budgets do not grant authority. One in-flight mutation and serialized sequence consumption stay. | Two HTTP requests and three SQL scopes per pulse: issuance, preliminary public-material read, final acceptance. Recovery adds a fresh challenge/proof. Bounded cache/windows avoid permanent pulse rows. Smallest extension of existing client; explicitly sized below. **Recommended.** |
| B — Session-bound next-nonce chain | Server issues the next random nonce with each accepted pulse/initial Session extension; sign it with the same Runtime key, execution secret and sequence/fence. Atomic consume/rotate, final expiry and revocation can preserve meaningful replay resistance. Counter alone is insufficient. | One HTTP request, normally two SQL scopes including public-material read, per pulse; lost next-nonce responses need fresh signed recovery/inspection, careful nonce journaling and concurrent recovery/renewal rules. Changes mandatory fresh-challenge profile and original response extension. Reasonable future optimization, greater new protocol surface now. |
| C — finite batch of independent server challenges | Exact per-nonce binding/expiry and one-use consumption still required; no advance authority beyond current lease. | Reduces round trips but not proof writes; a useful batch is bounded by the 60-second live lease, increases occupied slots and complicates lost-batch recovery. Little gain at 15-second pulses. |
| Counter/timestamp without a server nonce | A valid signature plus secret can authenticate a request, but sequence does not itself prove freshness; unused presigned requests and time synchronization need a different explicitly reviewed policy. | Violates the current nonce/timing client profile. No need to introduce that protocol revision for this capacity problem. Not selected. |

**Recommendation and sizing decision.** Introduce a dedicated `presence` traffic
class for **heartbeat issuance, heartbeat recovery issuance and their signed
submissions only**. Legacy Session inspection, creation/replacement, enrollment,
operation recovery and certificate probes stay in their Pass 3 classes at unchanged
limits. Classify by exact raw route plus validated finite purpose; a claimed field
cannot move an old operation into the larger budget. Shared listener/body/timeouts,
current authority and bounded audit controls still apply. Reserve the legacy
allowance rather than raising its limits or charging heartbeats to it.

No required installation size was supplied. Propose **100 concurrently connected
Runtimes**, including **100 on one Machine certificate**, because it covers every
representative deployment requested and tests a meaningful shared-Machine case.
This is an acceptance/sizing target for Craig to approve, **not** an arbitrary
registration maximum, measured performance, or a universal product limit.

| Dedicated presence control | Proposed initial limit | Basis/consequence |
| --- | ---: | --- |
| Issuance/minute, installation and per certificate | 600 each | `4 * 100 * 1.5`: normal 400 plus 200 fresh recovery/additional issue calls. All-one-cert case has equal capacity. |
| Pre-crypto signed attempts/minute, installation and per certificate | 1,200 each | At most two attempts per allowed issuance on average; rejects/replays count, never renew. Legacy 60/240 untouched. Increased crypto allowance is a proposed policy requiring approval/load evidence. |
| Outstanding presence proofs, installation | 400 | Four per 100-Runtime target. Legacy retains its own reserved 256 slots; total possible open proofs is 656. No cross-class global starvation. |
| Outstanding proofs per Runtime/certificate | Four **combined across classes** | Preserve exact Pass 3 pair bound; normal client needs one mutation proof and possibly one recovery proof. Other proofs may temporarily contend on that same pair. |
| Proof lifetime | At most 60 seconds, shortened by current lease/certificate | No batch or admission budget extends authority. |

At N = 1/5/10/25/50/100, dedicated issuance headroom is respectively
596/580/560/500/400/200 per minute, including when all share a certificate.
At 100, recovery for 50% of pulses fits issuance (600) and attempts (600 <= 1,200).
One extra recovery per Runtime/minute uses 500 issuance and 500 valid attempts.
Recovering **every** pulse would need 800 issuance and is outside this proposal;
rate limiting may cause legitimate lease expiry and must never extend grace.
With no extra traffic, theoretical issuance capacity becomes 150 Runtimes, but
the proposed acceptance target remains 100 with headroom. Hundreds beyond that
need a reviewed larger bounded profile **and real measurements**, or alternative B.
For example, 200 needs at least 800 normal / 1,200 headroom issuance per minute;
an all-shared certificate must support that same rate. Do not promise this by
configuration arithmetic alone.

An outage/startup burst still has **legacy** create/enrollment limits. A hundred
new Session creates sharing a certificate need at least four rolling-minute batches
at 30/minute (roughly three minutes from the first batch to the last), plus any
enrollment/recovery calls. Presence does not consume those batches. Do not widen
legacy limits or silently replace live Sessions to accelerate reconnection.

Use `runtime_presence_challenges`, a bounded proof cache tied to exact Session,
integration, purpose, intent and sequence. Separate `runtime_presence_admission`
rows (one global, one per registered certificate) hold at most 600 issuance times
per scope in an exact rolling window under Registry serialization. Retain only
registered-scope rows, prune expired entries, and persist updates with proof
issuance so backend restart cannot reset issuance capacity. No row per pulse for
rate accounting. A PG clock regression relative to the stored window holds
issuance; it never clears the window or fabricates fresh time.

Use a distinct bounded monotonic deque for presence pre-crypto attempts, no more
than 1,200 admitted events. Preserve the legacy deque and its restart semantics;
do not claim durable attempt throttling. Restart cannot revive a consumed nonce
or closed/expired Session. An optional public Retry-After is advisory, not a new
lease. An authenticated Machine can exhaust its class; this is bounded DoS exposure,
especially for a shared certificate, not guaranteed fair scheduling among its
Runtimes. Per-class budgets protect legacy allowance, not CPU/DB isolation. Keep
bounded worker concurrency/queues and test legacy progress under presence saturation.

The existing SQL issuance window is durable and has a certificate/time index, but
global/open counts still inspect retained historical rows; it should not be reused
as a high-frequency historical heartbeat log. Legacy counts/history remain intact.
Consumed/expired presence proofs can be pruned in bounded batches; one-use safety
also relies on monotonic Session sequence/closed-intent state, so deleting a cache
entry can never make its old request admissible. Issuance does not invalidate any
other live proof or reserve operational authority. No pulse operation/audit history.

**Write volume, not a throughput claim.** At 100 Runtimes normal traffic is 400
pulses/minute = 6.67/second; two HTTP requests but **three SQL scopes** (including
pre-signature public-material read) give about **20 transactions/second**.
Issuance updates two bounded windows and inserts one cache row; acceptance consumes
that row and updates presence: about **2,000 row mutations/minute**, plus bounded
pruning and actual state changes. WAL/index/page costs and existing global Registry
serialization require measurement; bounded storage is not zero write amplification.
At one Runtime this is 5,760 pulses/day, hence about 28,800 row mutations, without
5,760 permanent proof/audit records. Alternative B could reduce this later.

G1 must use synthetic clients/provider facts and real PG/HTTP/signing/transport
paths at 1/5/10/25/50/100 Runtimes, dispersed and shared certificates, phased and
synchronized starts, 50% recovery injection, competing legacy operations, invalid
proof floods and backend restart. Show fixed retention bounds, no starvation of
legacy control operations, p99 issue-to-commit under five seconds and no unintended
expiry during a 15-minute healthy steady run at the approved 100-Runtime target;
smaller matrix cells use bounded smoke/boundary runs, not a new soak-test framework.
Time-skew/overload controls must deny safely. A 15-second phase offset/jitter avoids synchronized steady pulses without
changing interval/lease. These are **proposed acceptance targets**, not measured
results. Failure returns for sizing/serialization review; no second store, Redis,
worker expansion or security fallback. **Craig decision:** approve A, the dedicated
limits and 100/shared-certificate target, or specify another required capacity.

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
   bounded exact result and current observations atomically. Repeated per-dimension
   samples cannot gain freshness from another dimension's update or a new envelope.
   SQL checks/conditional updates enforce monotonic sequence,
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

The journal contract remains platform-neutral; Windows DPAPI is its first concrete
protector. Linux candidates, prerequisites and assurance limits are in §2.1. The
atomic expected-version/ownership/uncertainty rules apply to every platform; an OS
credential store cannot replace them. No Linux/macOS production custody is claimed.

## 8. Manifests, revisions and verification

Initial publication is Owner-controlled (D4). Both Agent and Runtime manifests use
format version 1, independent of Runtime wire protocol version. A document contains
up to 64 unique bounded capability names/descriptions, explicit `kind` (`integration`
or `agent`), declaration source (Agent, adapter or Owner), implementation source
and optional adapter identity. Source, implementer and publisher are distinct. It contains no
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
| `runtime_presence_admission` | Dedicated bounded rolling issuance windows for global and registered certificate scopes; legacy limits remain separate. |
| `runtime_observations` | Bounded meaningful state changes, server/sample times, exact binding/source and sanitized reason; proposed 256/Runtime and seven-day ceiling. |
| `capability_manifests` | One aggregate per Agent or Runtime, current revision pointer/high-water/confirmed epoch. Explicit Agent FK and optional Runtime FK with exact parent constraint. |
| `capability_manifest_revisions` | Immutable content/provenance; FK to aggregate; unique aggregate/revision number and Owner operation UID; current pointer must name that aggregate's revision. |
| `capability_verifications` | Immutable method/criterion/result/evidence plus separately attributed producer, verifier and Owner acceptance for an exact declaration/revision/scope. One atomic result/attestation record, not a generic evidence graph. |

Each persistent record has its own application-generated UUID `uid`; scope/natural
uniqueness is separate. These tables implement concrete requirements, not a new
history, activity, universal capability or Connector framework. SQL enforces exact
parent/revision membership, immutable identities/content, stable partial indexes,
FKs and one-way transitions. Application native rules also validate them. No
time-dependent partial indexes, schema creation at startup or second runtime store.
Only operational cache/history tables receive narrowly bounded pruning privileges;
application audit, manifest/evidence and authority history cannot be deleted by
the runtime role. New repositories share the existing injected SQLAlchemy Session.

### 8.1 D4 — terminology, authority and minimal records (proposed)

**Concern/evidence.** v2.3 §9 distinguishes declarations, verification and source;
it does not make an Owner attestation proof of Agent performance. Pass 3 has no
capability records to migrate, and no Runtime route can claim Owner identity.
Conflating producer, verifier and accepting authority would create false assurance.

| Concept | Meaning / source | Persistence and authority |
| --- | --- | --- |
| Declaration | A bounded claim by Agent, adapter or Owner, with explicit integration/Agent kind and implementation source | Published only as an immutable Owner-approved manifest revision. A claim is not a result. |
| Observation | Authenticated report of a fact, or labelled adapter mapping/inference | Existing bounded current observation/change history, exact source/binding/sample. No independent evidence system or Owner attestation implied. |
| Evidence | A public test artifact, bounded observation or approved actual operation bearing on a criterion | Opaque reference + digest in the verification record; source/run UID and measured-vs-supplied digest provenance. No server URL fetch, arbitrary file read, secret/prompt upload or artifact store. |
| Verification | Identified procedure evaluates evidence against an explicit versioned criterion | Immutable result UID, method/profile/criterion version+digest, outcome and exact subject/scope. Procedure may be a test harness or an identified human review; record the real verifier. |
| Owner attestation | Authenticated Owner accepts a particular result/evidence/criterion as recorded | Separate attribution/time/operation/epoch fields on that same immutable result, committed atomically with audit. It is acceptance of evidence, not an assertion that Craig ran the test or the Agent performed it. |
| Demonstration | The actual intended Agent performs a bounded approved operation | A kind of evidence/verification method, with actual context/run/operation provenance and G2 approval reference. A declaration or adapter-generated response never counts. |

An Agent manifest describes the logical Agent's general claims. A Runtime manifest
describes that exact Runtime's integration and any explicitly scoped Agent claims;
neither silently inherits green results from the other. Both can use the same small
document shape and explicit `kind`. Integration examples are context observation,
authenticated heartbeat and Session recovery. Agent examples are engineering,
research and technical review. They are different names/criteria: verifying the
first group never certifies the second. A Runtime Agent-capability result identifies
its parent Agent and exact Runtime/context, never all sibling Runtimes.

Recommend Owner publication initially. An adapter **may report a proposed technical
declaration** as bounded observation data, at most eight entries within the existing
4 KiB observation limit, deduplicated in current state. It may report adopted
revision/digest and current observed support/unsupported/failure. This is not a
publication API or permanent proposal queue. Owner forms can prefill those facts
with actual source and current sample/binding, then show the selected full document
digest for explicit publication. No extra proposal table/registry is needed.
An Agent-reported suggestion is likewise an unpublished labelled claim, never an
Agent self-update of an accepted manifest. Publishing any update requires Owner
approval. No new Agent messaging/authoring path is implemented in Pass 4.

Evidence production stays with the relevant test tool/adapter/approved operation;
Craig need not manually invent technical fields. Use a bounded typed public
verification report to prefill the Owner acceptance command, with reference/digest,
producer, actual verifier, method and tested-at time. The native confirmation shows
claim kind, criterion, subject/revision and digest. It neither runs scripts nor
fetches untrusted report paths/URLs. Owner acceptance uses a fresh exact-body grant.
Runtime reports cannot populate the authenticated Owner fields. No automatic
promotion of self-reported tests, machine attestation or signatures to Owner approval.

The concrete `capability_verifications` record stores Agent UID, optional exact
Runtime UID, capability/kind, revision, result (passed/failed/unsupported/inconclusive),
profile/category/criterion, actual implementation source, adapter/version/schema,
environment/config/context generation and key/cert/association where relevant,
evidence/run/approval reference+digest, producer, verifier, tested time, accepting
Owner UID/operation/epoch and server recorded time. Evidence producer and verifier
may coincide; accepting Owner is still derived from authenticated authority.
Snapshot data need no independent persistent entity unless actually independently
managed. Declaration uses its manifest revision UID plus unique name; observations
use existing sample UID; an external artifact retains its opaque reference. This
avoids independent Evidence, Demonstration and Attestation services/tables whose
lifecycles are not required here. Result and acceptance are distinguishable facts
within one atomic record. Record kind is `accepted_result` or `acceptance_withdrawal`;
the latter has a required prior-result UID and Owner reason/operation, with no
fabricated test outcome or tested-at time. A withdrawal appends that immutable
record and audit via the same protected use case, never edits history or pretends
a previously passing test failed. A later accepted result CAS-links the current
head; a withdrawal cannot be bypassed by reimporting an older passing report.

**Alternatives/tradeoffs.** Owner-authored-only facts are safe but laborious and
misattribute authorship. Automatic adapter publication/acceptance reduces clicks
but makes a self-report look independently verified. Separate upload/verification
workers and evidence stores add a generic framework. Recommend source-prefilled,
Owner-published manifests and source-prefilled, Owner-accepted identified results.
Current observations are automatic; administrative acceptance is explicit.

Examples: a PG/wire harness passing authenticated-heartbeat conformance produces
an **integration** result verified by that harness and accepted by Craig. No actual
Agent work happened. Observing a real Codex context transitioning Busy produces
context-observation evidence, **not** software-engineering competence. A separately
approved actual review with a retained public result and defined review criterion
can be recorded as an **Agent demonstration**, limited to that tested context and
operation. It never authorizes future project access or proves universal competence.
**Craig decision:** approve this publication/attestation model, explicit claim kinds
and bounded proposal/report handling; do not delegate a self-certification policy
to Dot.

### 8.2 D5 — verification taxonomy and applicability (proposed)

**Concern/evidence.** v2.3 §9.6 requires scope-aware current applicability and
retained history; it does not require a universal 24-hour expiry. The prior ceiling
had no measured failure model. Remove it. The unrelated **24-hour Session-operation
recovery cutoff** in Pass 3 remains unchanged.

| Category / initial profile | What a pass establishes | Recommended age rule |
| --- | --- | --- |
| Structural / `manifest_structure_v1` | Exact declaration/document satisfies its named schema/criterion | Change-driven only. Immutable same bytes/schema do not stop conforming at 24 hours. No execution/availability claim. |
| Adapter conformance / `adapter_conformance_v1` | Exact implementation/version/profile passed identified compatibility and behavior tests | Change-driven only for tested artifacts; require exact code/build/schema and relevant test configuration. Report tested-at, not current host health. |
| Environment snapshot / `environment_snapshot_v1` | Exact required native dependencies/configuration/key/transport were checked in the specified environment | Change-driven matching of all profile-relevant fingerprints; snapshot labelled checked-at. Availability still needs a fresh observation. Unobservable dependencies make current applicability inconclusive rather than silently matching. |
| Operational observation (not an attested verification profile) | A reported current fact about Connector health, context availability or execution | Separate 30-second maximum observation age, also capped by lease and measured sample age; no durable verification refresh. |
| Agent demonstration / `agent_demonstration_v1` | Actual selected Agent performed the specified bounded operation against a criterion | Preserve the historical demonstration; change-driven relevance to the exact tested scope. Show demonstrated-at and result, never a permanent current competence/readiness badge. |

These are a small versioned set of criteria in code/documentation, not a plugin
registry, configurable script engine or generic verification framework. The first
three verified integration names remain context observation, authenticated heartbeat
and Session recovery; a result identifies which category/criterion tested it.
An Agent demonstration requires separately approved G2 activity; illustrative
declarations do not require adding business-task execution to Lighthouse.

For these initial profile IDs, required factors are fixed, not selected by the
submitting adapter or left for Dot to decide:

- `manifest_structure_v1`: exact subject/claim/revision/document digest, format
  version, validator/criterion version and accepting epoch. No Runtime key,
  environment or context dependence; this verifies document structure only.
- `adapter_conformance_v1`: those declaration/acceptance factors plus exact adapter
  code/build/version, provider wire schema/profile, tested OS/runtime/dependency
  versions and test configuration/fixture digest. No claim about a live production
  context or its key/Session. Report the tested environment, not every deployment.
- `environment_snapshot_v1`: declaration/acceptance factors plus exact Runtime,
  integration binding, adapter/schema, installed OS/runtime/dependencies, environment
  UID/config fingerprint, context generation and originating key/certificate/
  association/fence. This conservative initial profile checks the actual assembled
  integration path; a partial observation cannot be submitted as its pass.
- `agent_demonstration_v1`: the environment-snapshot factors plus exact selected
  Agent, bounded operation/run, criterion and G2 approval reference, actual result
  artifact/digest and provider/model identity where reported. If a required identity
  is unavailable, limit the recorded historical claim accordingly; do not invent
  it or label an unsatisfied scope currently verified.

The matrix below explains relevance categories; these fixed initial mappings
resolve its conditional cells. Any narrower/different future method needs its own
reviewed version, not caller-supplied exclusions. All profiles retain tested-at,
actual producer/verifier and accepting Owner separately. A validated input schema
pass is not automatically a stored Owner-attested structural verification.

| Change/event | Structural | Adapter conformance | Environment snapshot | Agent demonstration |
| --- | --- | --- | --- | --- |
| Referenced manifest revision/claim kind/capability removed or changed | Inapplicable to new head | Inapplicable | Inapplicable | Historical only for old claim |
| Verifying criterion, format or relevant protocol/schema version | Invalidate affected result | Invalidate | Invalidate if dependency | Invalidate if dependency |
| Adapter identity/version/code/profile | Only if criterion depends on adapter | Invalidate | Invalidate | Invalidate when integration-dependent |
| Environment identity, OS/dependency version or config fingerprint | Only if explicitly in criterion | Invalidate if test dependency | Invalidate | Invalidate tested-context relevance |
| Context-generation identity / selected context | No dependency for pure structure | Only context-dependent conformance | Invalidate context-dependent check | Invalidate context-scoped applicability |
| Key, Machine certificate/association or Session fence | No dependency for pure structure | Invalidate if signing/transport/Session criterion exercised it | Invalidate relevant trust/transport check | Invalidate if demonstrated through that binding |
| Protected authority epoch advances | Prior acceptance stale; reconfirmation/new result required | Same | Same | History retained; no current accepted applicability |
| Relevant revocation/suspension/explicit attestation withdrawal | Deny affected acceptance/participation | Invalidate affected trust-dependent result | Invalidate | Historical only where affected |
| Newer failed/unsupported/inconclusive result for same criterion and scope | No old pass selected | Same | Same | Same |
| Heartbeat, read, ordinary login, or time passing alone | No refresh/no expiry | No refresh/no expiry | No refresh; volatile availability separately ages | No re-demonstration implied |

Every profile explicitly lists relevant factors and required evidence; **unknown
or unmeasured required factors fail current applicability**, not a wildcard match.
Environmental/cryptographic changes irrelevant to a pure schema check need not
expire that check. Material changes cannot be dismissed by caller-supplied
`not_relevant`; profile selection/digest and its factor mapping are fixed and
validated. Exceptional recovery stales all prior Owner acceptance regardless of
whether the underlying immutable artifact could still pass its structural test.

Current applicability requires current/reconfirmed manifest, exact subject/kind,
latest nonsuperseded result for the same criterion/scope, passed supported profile,
all relevant matches and no invalidation/withdrawal. Compare-and-set the previous
result UID when accepting a new result; use server recording order, not an
untrusted timestamp to choose a convenient older pass. An imported older successful
artifact cannot clear a newer failure: returning to passed needs actual new
verification after that failure with explicit provenance/Owner acceptance. A result
from another category or environment cannot cancel a failure of a required current
criterion. Do not compute a single green capability from whichever pass exists.

**Time alternatives.** A universal age is simple but arbitrarily discards stable
structural facts and encourages ceremonial re-attestation. Per-method maximum age
is appropriate only for a stated time-sensitive criterion; Owner reconfirmation
alone does not rerun it. Recommend **no universal timed expiry** and no timed
verification profiles in the initial bounded set. Future profiles may specify a
reviewed maximum age selected by Craig (not the reporting Runtime) with a failure
model and actual revalidation method. Changing a profile creates a new version;
no remote Runtime TTL override or new policy-management UI. Display tested/recorded
times and remaining limits wherever a time-bound profile is later approved.
This accepts the risk of unobserved external/provider change; current availability
observations and explicit version/config evidence mitigate it without pretending
a 24-hour timer proves correctness. Unknown context/model/provider changes cannot
be independently attested by Lighthouse.

**Observation freshness stays separate.** Connection uses the authoritative
60-second lease. Connector-health, context-availability and execution observations
each have their own sample identity/time/source and freshness result; they may
share an envelope but must not refresh each other. A newly measured healthy
Connector sample can coexist with stale context/execution samples. The proposed
30-second formula in §4 applies per dimension; cached facts retain their original
sample age. Keep proposed change history at 256 per Runtime and at most seven days;
this retention does not delete audit/verification history or create a Busy timeout.

UI presents orthogonal labels: **Declared** (claim), **Observed** (fact and source),
**Verified** (named applicable passed criterion/accepted result), **Stale** (old or
scope-mismatched evidence), **Unsupported** (method/adapter explicitly cannot provide
it), **Inconclusive** (insufficient evidence), **Failed**, and **Revoked/invalidated**
(explicit authority/security withdrawal). Old facts/results remain visible with
reasons; no older pass remains an overall green status after a newer applicable
failure. An authenticated current technical failure suppresses any green current
support display immediately, while a structural historical pass can still be read
as that limited fact. A proposal, heartbeat or Owner acknowledgement does not turn
into Agent-demonstrated behavior. Verification is independent of authentication,
RoleAssignment, authorization and external provider permissions.

**Craig decision:** approve these categories/change-driven rules, 30-second
per-dimension observations and 256/seven-day change retention; identify any actual
time-sensitive verification criterion needing a different method-specific ceiling.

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
manifest aggregate/subject identities, current revision UID/digest, revision
high-water and latest criterion/result UID/digest summaries to the existing current
capture. Include current Runtime ParticipationMode/version in its Registry summary;
these administrative facts must not silently revert Normal after restoration.
Bound the entire export to the existing 4 MiB/16,384 entries; include summaries
in the count, never truncate.
Do not export journal secrets, proof hashes, provider credentials or raw evidence.

Exceptional recovery, with or without a database restore, keeps all Pass 3 blanket
retirement behavior. Before external ready state, also invalidate current presence
proofs/hashes and integration admission, mark observations historical and require
manifest-head reconfirmation in the new Owner epoch. All prior verification
applicability becomes stale; no historical pass is automatically promoted.
Restore does not need to invent the current Agent process's status. Reconcile
ParticipationMode from the protected current capture; retain Draining through
reactivation. Missing/ambiguous mode information holds participation restricted
pending explicit Owner confirmation/clearance, never infers Normal from an older
backup. This does not change the blanket trust-retirement policy.

Preserve restored manifest/evidence content. Use current capture high-water values
to avoid reusing known lost revision numbers. Record missing post-backup revision
UID/digest/high-water and known latest verification gaps on the immutable recovery
receipt; do not fabricate lost content or pretend backup history is complete.
Owner reconfirmation publishes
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
| Forged self-reported capabilities | Typed source-labelled proposals/observations only; Owner acceptance is attributable but does not manufacture evidence or Agent behavior. Never permissions. |
| Old restored presence or green evidence | First-request recovery gate, epoch retirement, stale applicability/reconfirmation and high-water gaps. |
| Traffic/storage growth | Proposed separate finite presence budgets/cache and unchanged reserved legacy admission; bounded history, measured capacity before acceptance, no pulse audit or extra service. |

### 11.1 Cross-cutting dependencies and remaining risks

| Dependency/question | Resolution or explicit remaining decision |
| --- | --- |
| D2 vs Pass 3 compatibility | Fresh RFC proof, key/secret/Session/fence, 24-hour original recovery and final serialization remain. Only new purposes use dedicated admission; approve limits and test both classes together. Current inspection still uses legacy admission. |
| D3 vs v2.3/future Pass 5 | Approve the explicit specification amendment before implementation. Role occupancy is never a mode or observation side effect. Future new-work checks remain Communication Core, not Pass 4 code. |
| D4/D5 | D4 supplies claim kind, method, producer/verifier/Owner and exact scope; D5 consumes those facts. Neither an attestation nor manifest adoption grants authorization or a self-reported green result. Approve them together. |
| D1 vs D2/D5 | Platform adapters must preserve wire bytes/secret custody/deadline uncertainty and supply version/environment provenance. Windows packaging and 100-Runtime load are unmeasured assembled requirements; the earlier probes do not discharge them. |
| Restoration | One protected epoch/control, v2 public capture including mode/capability summaries, stale observations and accepted results; no restored positive status or implicit mode clearance. PG remains sole server store. |
| Additional infrastructure/abstractions | No Redis, service bus, verification worker/engine, universal capability base, Party/History/Activity system, new package manager or extra backend worker. Proposed rows have concrete owners. |

Principal residual risks: raised **presence-only** crypto/SQL load still shares
one backend and the Registry lock with legacy traffic; a large rolling-window row
is bounded but can be hot. Shared-certificate clients can suffer another client's
bounded DoS. Platform-neutral interfaces do not establish Linux custody. External
provider changes may be unobservable; snapshot applicability and current availability
must remain honest. More dimensions can confuse the UI unless source and intent
are shown independently. These are acceptance/design tradeoffs for Craig, not
permission for fallback implementation or another infrastructure initiative.

**Decision packet:** D1 Windows-first neutral contracts/helper profile; D2 dedicated
admission and 100-concurrent/shared-certificate target; D3 formal mode/Busy amendment;
D4 publication/evidence/attestation authority; D5 method-specific invalidation and
separate observation/retention rules. All remain **proposed**. If Craig selects a
different capacity or time-sensitive criterion, revise the bounded numbers/profile
and corresponding handoff before release. G1, G2 and G3 are all closed.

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
