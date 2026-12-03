# Runtime client contract for Pass 3 and Pass 4

Status: approved with Craig's 2026-12-02 release of Issue #73 for bounded Pass 3
implementation/disposable tests; no implementation or production client is
supplied by this document. Production operations remain separately gated.
All nine Pass 4 decisions are Owner-approved: D1–D5, autonomous Connector and
A1/B1/C1. **Issue #75 G1 is released; PR #77 is its implementation candidate.
G2 and G3 remain CLOSED.** Source and synthetic acceptance do not activate a
production Connector or authorize an actual Agent context.
Date: 2026-12-02. Codex owns the design/review; Dot implements the approved Pass 3
backend and test harness. The [Pass 3 brief](agent-registry-pass3-design.md) owns
protocol policy, exact routes, Session proposals, recovery and acceptance. The
[Owner handoff](agent-registry-pass3-handoff.md) and
[current specification v2.5](../architecture/agent-registry-identity.md) remain
authoritative; its version note preserves immutable v2.3 for the original Pass 3 scope.

**Current Windows Codex profile, Owner-selected 2026-12-03:** CLI
`0.173.0-alpha.4.1`, non-experimental aggregate schema SHA256
`b10b8bc4435e24ea060b2b3f5e6126f651f6412f5c94929d3eea742b5b9d1387`.
The initial `0.171.0-alpha.13.2` inventory remains historical evidence in the
[investigation](agent-registry-pass4-investigation.md#4-installed-codex-and-public-interface-evidence).
The six consumed initialization/read/status definitions match that snapshot;
the full schema and exact build pins changed. The observer still polls only its
selected context with `includeTurns=false`, rejects unsupported profiles, never
answers approvals, and reports context incarnation as Unknown. This offline
compatibility update is not G2 acceptance or permission to open a real context.

Pass 4 consumes this provider-independent boundary. Pass 3 must not implement
production Codex/Dot adapters, model-provider SDKs, Connector process management,
execution-context detection, heartbeat/renewal, presence, assignments or messaging.
The following operations describe responsibilities, not a requirement for one class
per row, a particular implementation language or another client framework.

## 1. Ownership and client configuration

The Runtime owns its independent private signing key and per-execution secret.
The Machine TLS credential is separate. Owner credentials, GitHub credentials,
OpenBao credentials and Caddy's internal proxy key are never client inputs.
Runtime authentication works without a ProjectRole and never grants Owner authority.

An operator-provided private binding supplies the fixed Lighthouse HTTPS origin,
public server trust, expected installation/audience, Runtime/key and current
Machine/certificate identifiers, local signing-key handle and Machine TLS key
handle. Runtime caller input cannot select another backend URL, CA or arbitrary
key. Local machine bindings and key material remain outside tracked files.

For KEVEN self-hosted use, a fixed connection binding maps only that configured
origin to its IPv4 loopback **Caddy** publication. The URL authority, SNI, server-name
verification, signed target and application audience remain unchanged. The binding
does not address backend 8000/8001 or require a global DNS/hosts/firewall change.
Remote clients use the approved LAN route to the same origin and Caddy policy.
Failure of either route must not cause direct-backend, HTTP or insecure-TLS fallback.

Public server responses are untrusted until received over the configured verified
transport and checked against the client's intended operation. A challenge is a
proposal, never proof of enrollment, admission, an active Session or Agent activity.

## 2. Provider-independent capabilities

| Capability | Input and result | Required behavior |
| --- | --- | --- |
| `RuntimeSigner.public_key()` | Runtime's local key handle -> canonical P-256 public SPKI, algorithm and fingerprint | Never returns private bytes. A registered key UID is checked against the binding; enrollment may initially identify the candidate by public fingerprint. |
| `RuntimeSigner.sign(prepared)` | Immutable RFC 9421 prepared signature base and fixed approved algorithm -> signature bytes | Uses the exact selected local key. The Windows production target uses CNG. Existing Linux wire-conformance fixtures use disposable software signing keys for protocol compatibility only; they provide no production Linux custody assurance. The maintained protocol library prepares/applies standard signatures and handles platform encoding conversion; do not hand-build a signing envelope or export a CNG key. |
| `MachineTlsTransport.send(request, deadline, cancellation)` | Final immutable request -> bounded status/headers/body or sanitized transport/unknown-outcome failure | Uses the Machine TLS key, verified server CA/name and fixed origin. Windows uses Schannel with a certificate-store/CNG handle. No raw private key, ambient proxy, redirect, cookie authentication or trust bypass. A local dial override changes only the network destination to Caddy loopback. |
| `RuntimeClient.challenge(intent)` | Exact purpose/operation/Runtime/key/certificate/association and execution verifier as needed -> validated challenge/proposal | POST only to `/runtime/v1/challenges`. Verify audience, purpose, IDs, server times, expiry and proposal shape. Retain the exact returned values for signing. |
| `RuntimeClient.enroll(authorization, candidate)` | One-use Owner authorization, candidate public key and operation UID -> candidate metadata, then proof/completion result | Uses `/runtime/v1/enrollments` and `/runtime/v1/enrollments/complete`. Never persist or log the one-use authorization; no token-based activation without candidate proof. Transition candidates remain non-authoritative until Owner activation. |
| `RuntimeClient.create_session(attempt)` | Retained operation UID/execution secret plus validated create challenge -> committed Session descriptor or explicit uncertain/denied result | POST `/runtime/v1/sessions` with exact signed proposal and secret-bearing Authorization header. The client does not generate a replacement Session UUID or guess the fence. |
| `RuntimeClient.prepare_replacement(attempt)` | Separate execution attempt and exact old Session -> verified non-authoritative proposal | Signed `mode=prepare-replacement`; expose public proposal UID/new Session UUID/fences for Owner review. Never approve a replacement itself. |
| `RuntimeClient.activate_replacement(attempt)` | Same approved proposal and fresh challenge -> original committed replacement descriptor | Requires server-confirmed exact Owner approval, current source state and the same execution secret. A changed source requires new Owner approval. |
| `RuntimeClient.recover_operation(attempt)` | Original operation/key/execution material and fresh recovery challenge -> original terminal result or explicit pending/unknown/expired status | POST `/runtime/v1/operations/recover`; no new Session, fence or lease. A different key or execution secret cannot claim the result. |
| `RuntimeClient.inspect_session(session)` | Exact Session descriptor, secret and fresh inspection challenge -> current valid descriptor or denied/expired status | POST `/runtime/v1/sessions/inspect`. Signs the exact Session UID/fence; does not renew a lease or report Agent availability. |

These capabilities are client-side responsibilities. The backend remains the
authority for key/certificate eligibility, nonce use, lifecycle, Session uniqueness,
fencing, Owner approval and operation outcomes. Platform SDK objects never cross
the backend's domain/service boundaries. Define production consuming Protocols
only where the approved implementation actually needs injection; this document
does not authorize speculative packages or a generic adapter registry.

On the signed `POST /runtime/v1/sessions` body the required wire mode is
`create`, `prepare-replacement` or `replace` respectively. It must agree with
the independently issued challenge purpose (`session_create`,
`session_replacement_proposal` or `session_replace`). Sign the full exact
proposal echo, including the observed old lease for replacement. A verified
prepare returns HTTP 202 and the public `proposal_operation_uid` and `proposal`;
it returns no active Session or execution verifier. Recovery and inspection
do not use a mutation mode.

## 3. Immutable request and result representations

A prepared outbound request consists of exact uppercase method, approved absolute
HTTPS target, bounded raw body bytes and required headers. Protocol preparation
and signing use the same immutable bytes that transport sends. Do not reserialize
JSON, rewrite the target, switch certificate/key or mutate covered fields between
preparation, native signing and transmission. Bearer and signature-base values
must have redacted diagnostics, no ordinary logging and no persistent serialization.

A Session attempt retains:

- Client application-generated operation UUIDv4 and purpose.
- Exactly 32 CSPRNG-generated bytes for this execution, held before the first
  request; only their SHA-256 verifier is sent in the challenge body/stored by
  Lighthouse. Raw secret travels only in the signed Authorization header over TLS.
- Runtime, original key, Machine/certificate, association and audience binding.
- The server's proposed Session UUID, expected active-slot Session/lease, expected
  fence and proposed fence, plus each challenge UID/nonce/deadline.
- Submission/outcome state and the original result when confirmed. A client must
  not silently replace these fields to turn a retry into a new execution.

The exact challenge fields and final serialized checks are specified in
[Session challenge and proposal contract](agent-registry-pass3-design.md#session-challenge-and-proposal-contract).
The effective fence is a typed pair `{authority_epoch, counter}`. Preserve both
integers exactly in every supported client; reject lossy number conversions. The
client must verify `proposed_fence == (expected_epoch, expected_counter + 1)` for
create/replacement and that the proposed UUID is present before signing. Server
validation remains mandatory regardless of this client-side check.

A committed Session descriptor includes operation UID, Session UID, Runtime/key,
Machine/certificate/association, authority epoch/counter, creation/lease expiry
and outcome. It contains no reusable secret. A recovered descriptor retains its
original UUID/fence/expiry and separately reports whether it is still current.
Do not overwrite a new current Session with a recovered historical result.

Recovery/inspection challenges propose no new Session or fence. Recovery signs the
original result UID/fence where present, and distinguishes those from the current
fence observation. It can confirm a historical committed result without restoring
its expired/revoked authority. New challenge nonces do not extend a proposal,
Session lease, Owner approval or operation recovery deadline.

## 4. Submission and lost-response state contract

| Client state | Permitted next action |
| --- | --- |
| Prepared, never submitted | Validate/obtain the matching challenge, sign once and submit that exact attempt. |
| Response confirms committed creation/replacement | Validate IDs/fence/original expiry, retain the descriptor and use only that Session. |
| Response lost, timeout, cancellation or commit acknowledgement uncertain | Mark the same attempt uncertain. Obtain a fresh operation-recovery challenge and prove the original key/secret. Do not automatically repeat the authority-changing POST or allocate a new operation. |
| Recovery reports pending or outcome still unknown | Keep the hold and perform bounded read/result recovery. Absence from one read is not proof that an in-flight request cannot commit later. |
| Recovery confirms committed result | Accept only the original Session UUID/fence/expiry. An already expired/revoked result is history, not a usable Session. |
| Server confirms terminal failure/stale/expiry with no Session and no outstanding authority to commit | An explicitly initiated new attempt may use a new operation/secret and fresh proposal, subject to the one-active-Session rule. No silent rebase or nonce replay. |
| Live Session conflict | Hold; wait for expiry or prepare a distinct proposal for explicit Owner replacement. |
| Recovery material lost in a process crash | Cannot reconstruct the old execution secret. Never claim the old Session; wait for the possible remaining lease or seek explicit Owner replacement. |

The server must make a terminal stale/failure result durable and invalidate its
remaining challenges before presenting it as proof that the operation cannot
later commit. Recovery reads serialize against the operation's final mutation.
No automatic mutation retry is permitted merely because a challenge is fresh.
Signed challenge replay remains prohibited even when a result may be recovered.

Pass 3's harness retains attempt material in memory. A future Pass 4 protected local
journal must preserve exact attempt/execution identity and distinguish incomplete
authentication from starting a new execution. Such a journal is not implemented
as a production Connector in Pass 3. Cancellation bounds client waiting; it does
not prove the server rolled back or physically stopped an earlier process.

## 5. Required conformance and Pass 4 handoff

Pass 3 must supply observable tests of the contract, using real backend behavior,
actual PostgreSQL 17 and isolated TLS/keys rather than only mocked method calls:

1. The same intent works with a Windows CNG signer/Schannel Machine transport and
   the Linux software-key/verified-TLS fixture. Keep platform assurances distinct.
2. A KEVEN-local Windows Runtime reaches **Caddy** using both non-exportable keys,
   configured TLS name/audience and loopback Caddy publication. No direct backend
   access, additional Windows account/session or firewall widening; preserve the
   existing remote-client source scope. Capture the proxy/certificate witness.
3. The challenge supplies the proposed UUID and expected/proposed fence before
   signing. Tampering with any binding, body, target or secret fails. Competing
   proposals and an expiry/state change during a PostgreSQL lock wait cannot
   create a Session from stale values or produce two active Sessions.
4. Drop creation and replacement responses after a real commit. A fresh recovery
   proof returns the original result with unchanged expiry and no extra fence
   advance. Different key/Runtime/secret is rejected; pending/unknown is held.
5. Recovery and inspection never renew. Epoch advancement, suspension, key/cert
   revocation, association closure and stale fencing deny further authority.
6. Migration proof uses the candidate destination in the durable transition, not
   a second open association. No operational authority exists before activation.

Evidence records exact checked commit, commands, Windows/.NET/CNG/Schannel and
Python/Linux/Caddy/PG versions, routes/destinations, outcomes and cleanup without
secret values. Configuration/API availability alone is not execution proof.
The earlier standalone signing/proxy checks are prerequisites, not acceptance of
this combined path. Production provisioning and live connectivity remain separately
authorized operations; use only an isolated candidate stack and test-owned PKI.

Pass 4 may supply the approved initial Codex integration through this contract after its own
authorization. It must not redefine proof, Session creation, lost-response handling,
lease/fence authority or Owner-controlled replacement to suit a provider SDK.
Any incompatibility returns for technical review rather than enabling a bypass.
Dot/other provider adapters remain future separately verified work.

## 6. Pass 4 autonomous Connector — approved ownership

The Connector is a Machine-local background service independent of Lighthouse's
desktop UI and backend. It owns Runtime authentication, Session coordination,
heartbeat scheduling, Agent observation, protected journal, local recovery and
diagnostics. Closing the desktop does not stop heartbeat; a hung observer cannot
block renewal. Heartbeat is an internal loop, not a separately deployed service.
The Owner independently operates the selected Codex App Server/TUI context.
Connector startup/shutdown never starts, loads, resumes, interrupts, stops or
terminates that host. No model invocation or provider credential/token management.
This architecture does not authorize service/autostart installation or live use.
G2 actual integration acceptance must demonstrate the Owner-operated TUI and
Connector simultaneously using the selected App Server/context: normal approved
Owner interaction and approval handling continue, while the Connector only
observes. Its disconnect/reconnect/shutdown must leave TUI and host operation
undisrupted. Sequential disposable-client evidence does not establish this case.
This acceptance requirement authorizes no test or Agent activity now.

Core consuming capabilities stay native/provider/platform-neutral: sign prepared
bytes, send an immutable request with fixed verified Machine TLS, protect/load/
atomically save a journal attempt, observe a specifically bound context and close
only owned I/O. Concrete OS/provider objects remain in outer adapters. No CNG/.NET/
DPAPI/PowerShell/D-Bus/path types cross those application contracts. One outer
composition selects provider and platform independently; no dynamic plugin framework.

Windows is first: CNG signing, Schannel/certificate-store Machine TLS, DPAPI+ACL
journal and pinned native helper/runtime/IPC without machine-wide .NET SDK. Preserve
the existing Windows user/logon and separate Agent App identities. Linux production
Connector custody/support is **deferred beyond Pass 4 and Lighthouse 1.0**; existing
Linux backend and disposable wire conformance stay required. The earlier software-
key fixture is not production Linux custody assurance.

The backend remains authoritative for current Session/key/cert/association/fence/
lifecycle/epoch and Owner mode. Client clocks/observations never establish Connected.
Failure stops renewal; the existing lease eventually expires, with no grace or
automatic takeover. Busy has no fixed timeout. Replacement still needs exact Owner
approval; restoring journal files never revives revoked or expired authority.

## 7. Presence request/response extension

Approved timing: 15-second heartbeat, 60-second lease, four misses diagnostic only.
Use the existing RFC 9421/P-256 signature, exact Content-Digest/raw bytes, fixed
origin/audience, TLS-derived Machine leaf and original execution secret. Keep
Pass 3 creation/replacement receipts immutable and the 24-hour original-operation
recovery cutoff. New Session-owned presence holds the same secret's hash and
renewable current lease; inspection returns those as distinct views, never rewrites
the original receipt or renews. Confirmed journal state can inspect a still-eligible
Session beyond 24 hours; absent original material cannot bypass the cutoff.

| Operation | Contract |
| --- | --- |
| Presence challenge, `/runtime/v1/challenges`, purpose `heartbeat` | Exact authority/Session/integration, execution verifier, stable parent intent, expected/proposed heartbeat sequence and sample identity. Approved A1 requires exact issuance replay/status; no renewal or Session-slot reservation. |
| Signed `/runtime/v1/heartbeats` | Echo exact challenge/intent/sequence/binding, typed observations and original secret in signed Authorization. Final server transaction revalidates current authority/time and consumes once; only committed success renews current lease. |
| Recovery challenge, same challenge route, purpose `heartbeat_recovery` | Original parent plus stable recovery-attempt identity; fresh independent proof for genuinely new recovery, idempotent exact retry under A1. No mutation, closure or renewal just by issuance. |
| Signed `/runtime/v1/heartbeats/recover` | Original committed receipt with original acceptance/expiry, serialized `not_accepted`, or explicit superseded/unavailable result. Never creates Session, extends lease, changes fence or invents original success. |
| Existing signed current Session inspection | Preserve original descriptor; separate current lease/heartbeat sequence/intent-watermark/provenance view. Read/reconcile only; no renewal or automatic replacement. |

Dedicated presence admission is approved: 750 issuances per certificate/global per
rolling minute; 1,200 signed attempts per certificate/global; 400 global open
presence proofs. Exact retries under A1 consume no new-issuance credit/slot;
new recovery proofs do. The four-open Runtime/certificate bound remains combined.
Legacy 30/120 issuance, 60/240 attempts and 256 global proof allowance stay separate.
Issuance rolling windows are PostgreSQL-backed and durable across backend restart.
The signed-attempt admission deque is bounded **process-local memory** and resets
on restart, matching Pass 3: there is no cross-restart signed-attempt rolling-window
guarantee. Restart does not reset durable issuance accounting, consumed-proof/
closed-intent state, Session fencing or heartbeat sequence. Those authoritative
checks still deny replay/obsolete authority; resetting a deque never renews a lease.
Do not relabel a legacy operation to use presence capacity. No Runtime quota,
additional budget increase or fairness guarantee follows from this contract.

The [Owner's 2026-12-03 amendment](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7391365791)
replaces 600 with 750 in both issuance scopes. The nominal 100-Runtime/15-second/
50%-recovery workload remains 600/minute, leaving 150/minute capacity margin.
No deadline, lease, one-use proof, exact retry or signed-recovery rule changed.
Migration `20261203_19` preserves charge timestamps and identities; no runtime
profile switch or automatic native-test/production authority is introduced.

The exact field/fingerprint/status reference below complements the
[design transaction](agent-registry-pass4-design.md#6-heartbeat-wire-and-serialized-transaction).
The observation is bounded to 4 KiB and the complete request to 16 KiB. Retain
post-lock PG time and all authority-race checks. Metadata/proofs/journal are not extra server authority. The
100-concurrent target, including shared certificate, is required future acceptance
with explicit load/recovery/legacy contention; it is not measured performance.


### 7.1 Strict typed presence issuance input

This is a presence-only extension; existing Pass 3 request shapes and UUIDv4
validators are unchanged. Reject unknown/duplicate fields, lossy numbers, NaN,
noncanonical UUID/base64/digest values and mismatched binding. All listed fields
are required, including explicit nulls for inapplicable recovery fields.

| Fields | Type and exact relationship |
| --- | --- |
| `purpose` | `heartbeat` or `heartbeat_recovery`; route remains exact POST `/runtime/v1/challenges`. |
| `installation_uid`, `authority_epoch`, `audience` | Exact configured installation UUIDv4, positive signed-64-bit epoch and existing fixed Runtime audience. |
| `runtime_uid`, `authentication_key_uid`, `machine_uid`, `machine_certificate_uid`, `association_uid`, `integration_uid` | Exact current UUIDv4 authority/binding, no substitution of another key/leaf/context. |
| `operation_uid`, `session_uid`, `session_fence` | Original Session operation/Session UUIDv4; typed fence `{authority_epoch,counter}`. Fence epoch equals body epoch; positive current counter, no new proposal/fence increment. |
| `execution_verifier` | Canonical unpadded base64url SHA-256 of the original 32-byte execution secret. The raw secret is never in the body; signed submission/recovery still carries it only in Authorization. |
| `intent_number`, `intent_uid` | Number 1..2^63-1 and exactly `uuid5(session_uid, "lighthouse-presence-intent-v1:" + decimal(intent_number))`. Canonical lower-case UUIDv5, public transient correlation only. |
| `expected_sequence`, `proposed_sequence` | Accepted heartbeat sequence snapshot and exactly expected+1, signed-64-bit nonnegative/positive respectively. Sequence exhaustion holds, never wraps. |
| `sample_uid` | UUIDv4 of the frozen observation envelope; distinct from per-dimension sample IDs. |
| `recovery_number`, `recovery_uid` | Both null for `heartbeat`. For recovery: 1..2^63-1 and exactly `uuid5(intent_uid, "lighthouse-presence-recovery-v1:" + decimal(recovery_number))`. Parent fields/sample/sequence remain original. |

Numbers use shortest ordinary decimal integer JSON tokens (no float/exponent or
booleans). `decimal(n)` has no sign/leading zero for positive counters. UUID strings
use lower-case hyphenated canonical form. Transient UUIDv5 never replaces a
persistent entity/operation/challenge UUIDv4. Normalize a valid equivalent input
representation before fingerprinting; do not accept an invalid representation
merely because it could be coerced. No caller-selected origin or algorithm.

Canonical fingerprint layout is the following **ordered JSON array**, not an
implementation-selected dictionary ordering:

```json
[
  "lighthouse-presence-issuance-v1", "<purpose>",
  "<installation_uid>", 1, "<audience>",
  "<runtime_uid>", "<authentication_key_uid>", "<machine_uid>",
  "<machine_certificate_uid>", "<association_uid>", "<integration_uid>",
  "<operation_uid>", "<session_uid>", 1, 1, "<execution_verifier>",
  1, "<intent_uid>", 0, 1, "<sample_uid>", null, null
]
```

The two numbers after Session UID are fence epoch/counter; after verifier come
intent number/UID, expected/proposed heartbeat sequence, sample UID and recovery
number/UID. Use standard JSON serialization of the validated values with
`ensure_ascii=True`, `separators=(",", ":")`, `allow_nan=False`, no newline/BOM,
then SHA-256 of those ASCII bytes; wire digest is lower-case hex. RFC signing
continues using the **actual raw request bytes**, not this array. This array is
idempotency identification only, no custom cryptographic authentication scheme.

The server computes the fingerprint; a caller-supplied digest is not authoritative.
For recovery, derive its parent fingerprint by using the same fields with purpose
`heartbeat` and the two recovery fields null. This makes a delayed original issuance
match the exact original parent; a recovery request cannot rebase its sample/sequence.
The journal retains those exact typed fields/fingerprints before sending anything.

### 7.2 Response, terminal status and signed echo

New issuance and exact replay both return HTTP 200 with `status=issued`, complete
validated input echo, `request_fingerprint`, `challenge_uid` (UUIDv4), `nonce`
(canonical base64url 32 public random bytes), original `issued_at`/`expires_at`
(server integer Unix seconds). Echoed times also supply RFC signature parameters.
No response flag, read time or retry changes that deadline or creates authority.
The Connector verifies the complete echo, derivations, fingerprint and intended
binding before retaining/signing it. Never infer success from transport alone.

Retained terminal issuance returns HTTP 200 with `status=consumed|expired|closed`,
the original identity/input fingerprint and known public challenge/times; `nonce`
is null. If signed recovery closed a parent whose issuance never committed, its
`challenge_uid` and times are null as well: no original descriptor is fabricated.
A terminal status discloses no heartbeat receipt; use fresh signed recovery.

Older detailed history returns HTTP 410 with only
`code=retired_intent_details_unavailable` and the requested public intent/recovery
identity. This is neither success nor failure proof; never mint a replacement or
advance local intent ownership from 410. Reconcile through the existing signed
Session/recovery contract, otherwise hold. Current invalid authority takes
precedence over replay/status disclosure. No cached response bypasses readiness,
current key/cert/association/fence or lease checks.

Conflicting retained identity/content or invalid next counter uses sanitized
409 `presence_intent_conflict`; malformed input 422, exceeded body 413, new-proof
admission exhaustion 429, invalid proof/authority 401 and storage/commit uncertainty
503. These new presence codes do not alter legacy routes/errors. Exact replay
lookup is after current authority/time validation and before **new** budget/slot
allocation, so a valid cached descriptor remains replayable when issuance is full.
For an exact retained terminal status, match the original fingerprint/sequence;
normal progress of accepted sequence does not rewrite that input or hide its
Consumed status. A genuinely new heartbeat intent requires expected sequence to
equal current accepted sequence; recovery/status of an original parent does not
require that historical expected value to equal today's sequence.
Bound ingress/queues/timeouts: zero new-issuance cost does not mean zero HTTP/DB cost.

Signed heartbeat echoes the same normal issuance input, adds `challenge_uid` and
the frozen `observation`; the envelope's `observation.sample_uid` supplies the
issuance `sample_uid` (no conflicting second sample ID). The example in the design
uses this nested representation. Echo `execution_verifier` as a hash only; the
verifier derived from signed Authorization must also equal it and stored state.
Recovery fields remain explicit null on heartbeat. Signed recovery echoes all its
recovery issuance fields plus `challenge_uid`; it carries no replacement observation.
RFC nonce/times/key/target/digest/secret binding and final one-use checks are unchanged.

Successful heartbeat returns HTTP 200 with the original operation/Session/binding/
fence, intent UID/number/fingerprint, accepted sequence/sample UID, server
`accepted_at`, resulting `current_lease_expires_at` and Owner mode/version snapshot
at that acceptance. Acceptance/lease timestamps preserve the existing Pass 3 UTC
datetime wire encoding and exact database instant; only signature challenge times
use integer Unix seconds. Persist before treating success as confirmed. That accepted receipt
is immutable even if current lease later renews. It is distinct from both original
Session receipt and current read projection. A recovered mode/lease snapshot never
overwrites a newer current projection; current inspection labels those separately.

Signed recovery returns HTTP 200 with `outcome=accepted` and that exact retained
receipt; `outcome=not_accepted` with the closed intent/watermark and **no** success
receipt; or `outcome=superseded_receipt_unavailable` without an invented receipt.
All outcomes are nonrenewing. When the accepted parent is targeted, its expected
sequence is the **original** value, not necessarily today's accepted sequence;
the server matches the exact parent/receipt rather than rejecting legitimate
recovery because its mutation already incremented the sequence. Original-result
expiry remains original; a separate current inspection can report current authority.

### 7.3 Three counters and bounded retention

Heartbeat sequence starts at zero and increments only with accepted renewal.
Intent numbers start at one and close sequentially; a signed nonacceptance may
advance the closed-intent watermark **without** advancing heartbeat sequence.
Only the next unclosed intent may be pending. Unsigned issuance cannot close it,
advance the watermark/lease/fence or reserve a Session slot. Old intent numbers
at/below the closed watermark never become new work, even after descriptor pruning.

Recovery numbers are independent, start at one for each parent and advance only
to request a genuinely new proof after the previous proof is terminal/expired.
Their issuance high-water is bookkeeping, **not** the signed closed-intent watermark.
No counter wraps. Rollback leaves every related counter/window/descriptor unchanged.
Closure and heartbeat sequence are checked atomically under the existing authority
serialization with fresh post-lock PG time. Refuse future/skipped parent numbers.

Keep one pending and one latest-closed parent metadata descriptor, the latest accepted
heartbeat receipt, current recovery descriptor/number and monotonic watermarks in
the existing Session-owned presence record. These descriptors hold references/
fingerprint/status/times only; the public raw nonce lives **only** in the ephemeral
presence proof-cache row and is joined for a usable replay response. Live proofs remain in the bounded
400-proof cache and combined four-open pair bound; no permanent per-pulse rows or
ever-growing UUID set. Public nonce is retained only while its proof is usable;
redact at consumption, expiry, closure or invalidation, including established TLS
and restoration races. Retained terminal descriptor/status has no raw nonce.
Before replacing a bounded descriptor, retire its exact detail explicitly; its
number still rejects replay via the watermark. Never overwrite the latest accepted
receipt with an unrelated nonacceptance. The original Session history remains.
Application/protected-trust exports exclude raw nonce. Future logical PG backup
must exclude data from this ephemeral presence-proof cache; preserve its schema
and all authority/history. Do not copy raw nonce into Session descriptors or any
other exported row. Restoration fences/invalidation remain required regardless of
cache exclusion; no old backup can restore a usable Session.

## 8. Approved A1 — issuance uncertainty and protected journal

A1 is [approved protocol policy](agent-registry-pass4-design.md#65-approved-a1--idempotent-presence-challenge-issuance).
It specifies:

- Before issuance, atomically persist parent intent number/derived stable UID,
  complete binding, expected sequence/sample and canonical typed request fingerprint.
  Presence-only public transient UUIDv5/counters distinguish retries without a
  permanent per-pulse identity store; entity/challenge/Pass 3 operation IDs stay
  UUIDv4. Do not globally weaken an existing ID validator.
- Exact issuance retry returns the same valid descriptor/nonce/times without
  extra budget or slots. Conflict rejects; expired/consumed/closed returns recorded
  status, never a new challenge. Concurrent duplicate requests commit one descriptor/
  charge. Rolled-back issuance can be created once by the exact retry. Restart uses
  durable state, not a new nonce assumption.
- Public nonce replay cache is bounded/short-lived, distinct from secret custody.
  Single-use consumption and current authority still apply. Terminal old details
  outside the fixed retained window return `410 retired_intent_details_unavailable`;
  closed-number watermark prevents resurrection or identity rebasing.
- Commit descriptor to journal before signature/submission. On uncertain signed
  submission, retain the same parent; no mutation retry/new parent. Journal a
  separate stable recovery identity/number and request its fresh challenge. An
  exact retry of that recovery issuance is idempotent too. A new recovery identity
  is permitted only after the prior proof is terminal, never a silent replacement.
- Fresh signed recovery serializes against delayed original issuance/submission:
  recover original success, or durably close nonacceptance and invalidate that
  intent's proofs. Unsigned issuance/status/absence cannot close the parent. All
  recovery paths remain nonrenewing. Unknown/expired authority stays held/expired;
  it cannot authorize a new mutation intent to evade uncertainty.

Journal phases distinguish intent-prepared, issuance-uncertain, descriptor-known,
mutation-uncertain, recovery-issuance-uncertain, reconciled, expired/revoked/hold;
these extend the existing enrollment/create/replacement states. Preserve exact
execution secret, operation/receipt, intent numbers/fingerprints and unresolved
outcomes. Current-user DPAPI, binding/epoch, owner-only ACLs, no links/reparse points,
exclusive process lock, expected-version atomic replacement/flush/readback and
fail-closed corrupt/missing material remain mandatory. No plaintext secret or
private key export. A process/OS interruption does not grant new Session authority.

## 9. Approved B1/C1 — observation, generations and authority

Five dimensions: authoritative Connection State; reported Connector Health;
Agent-Context Availability (Available/Unavailable/Unknown); observed OperationalState
(Idle/Busy/Awaiting input/Paused/Unknown); Owner ParticipationMode (Normal/Draining).
A loaded context waiting for approval is Available + Awaiting input. Busy means
observed execution, not a Lighthouse assignment, progress or authority. The Connector
cannot change mode, publish a manifest, accept/withdraw verification or acquire
ProjectRole permission through a report. Draining survives Idle/restart/rebind/
replacement/lifecycle and does not control external Agent work or release a role.

Each of the three reported observation dimensions carries its own source/sample/
sequence/age/freshness. Connection remains a current server authority/lease calculation;
Owner mode persists independently of observation age. Direct facts,
Agent reports and adapter inference remain labelled; inference includes method/
version and evidence. Maximum observation age is 30 seconds capped by actual sample
age/current lease. A new health sample cannot refresh old context/execution facts.
Observation pruning (256 meaningful changes/Runtime, seven days) excludes manifests,
verification, audit and authority history. Heartbeat never reruns a capability test.

Approved B1 requires separate `observer_generation_uid` (fresh local UUIDv4 each IPC
connection/subscription) and nullable actual `context_generation_uid` with its
declared source. Initial Codex metadata has no reliable incarnation witness: report null/
unknown, never derive it from thread/tree ID, timestamps, PID or reconnect. Reconnect
discards stale queued samples, obtains a fresh read and does not claim the Agent
was replaced. Current Available/Busy observations remain possible; D5 profiles
requiring unknown actual context generation are Inconclusive, with historical
results retained. Craig has explicitly accepted this initial integration limit;
do not implement a speculative context witness or require a known incarnation.

Craig approved C1, accepting Machine-certificate/installation admission as a shared
availability failure domain for Lighthouse 1.0, with no new Runtime quota. Claimed
Runtime UIDs before signature are not trustworthy fair-share identities. A valid
sibling can exhaust shared limits; post-signature attribution alone does not
protect earlier issuance/crypto admission. This is accepted Lighthouse 1.0
availability risk, not shared authority: each Runtime keeps its own identity/key/
secret/Session/fence/authorization. Do not implement Runtime quotas, an additional
authenticated allocator or a fairness scheduler; never claim availability isolation.

All nine decisions are approved and detailed in the design. No D/A/B/C decision
remains open. Only Craig can release the final Issue #75 handoff after review. No G1, G2, G3, live Agent or production operation is released
by this contract extension.

### 9.1 Current context-generation evidence representation

The initial Codex observation profile carries exactly
`context_generation_uid: null` and `context_generation_source: "unknown"`, alongside
`observer_generation_uid` and the existing binding/adapter/environment/per-sample
provenance. It defines **no `context_generation_evidence` object or known-incarnation
evidence payload**. Strict unknown-field handling rejects such an undeclared field;
do not fabricate a nonnull UID or substitute thread/PID/time/observer identity.

An optional versioned evidence object was considered. There is no reliable current
witness to populate it, and existing bounded provenance already attributes the
Unknown observation. Source/method/version/witness fields now would specify an
unsupported mechanism. Known-generation evidence therefore requires a future
reviewed observation-schema/profile revision with explicit compatibility and only
the bounded public references/digests/method metadata actually needed by a real
integration. No raw evidence, private information or provider credentials may enter
that future heartbeat representation. No witness service is introduced in Pass 4.

This is the current wire representation of approved B1, not a new identity policy.
Required unknown evidence remains Inconclusive; observer reconnect does not prove
context replacement. Native verification fixtures may exercise known-factor rules
without claiming that the initial Codex wire profile supports a known incarnation.
