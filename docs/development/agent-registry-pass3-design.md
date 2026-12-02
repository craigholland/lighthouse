# Pass 3 Technical Design and Security Decision Brief

Status: **Conservative Owner recovery policy approved by Craig on 2026-12-02;
acceptance refinements incorporated. Implementation gate closed, ready for
Craig's explicit release of the final documentation commit.**
Date: 2026-12-02.
Author: Codex, Lead Engineer. Dot owns implementation and Codex its independent review.

The [Owner handoff](agent-registry-pass3-handoff.md) authorizes investigation and
design. Its Stage 1 says: **"Stop after producing this brief. Do not modify
application code or migrations until Craig approves the technical design."** No application
code, migration, production credential, enrollment or live deployment is authorized
by this document. The approved recovery decision is recorded in Section 9.
Craig has requested these refinements before separately releasing implementation;
the policy approval does not release that gate. Production provisioning and
activation remain separately authorized operations.

## 1. Baseline and decisions for approval

[PR #72](https://github.com/craigholland/lighthouse/pull/72) merged into
`development` at `dfa83675b26e55c3177b4ef3c4b164f1782395f6`. That is the investigated
development head. Its source tree equals the independently reviewed final head
`d5e59bed3899a28e99ca69ff0c4bc06a575a2834`. Alembic has one head,
`20261202_08`; new revisions must follow the actual head at implementation time.
[Specification v2.3](../architecture/agent-registry-identity.md) governs; it is
unchanged. The [investigation and evidence](agent-registry-pass3-investigation.md)
record actual source findings, probes and inherited acceptance limits.

| Decision | Recommendation |
| --- | --- |
| Runtime proof | RFC 9421 HTTP Message Signatures, RFC 9530 SHA-256 Content-Digest, and ECDSA P-256/SHA-256. An explicit Lighthouse application profile supplies authorization and replay policy. |
| Libraries | Add `http-message-signatures==3.0.0` and its `http-sf==1.5.0` dependency; retain the existing `cryptography==50.0.2` and other pins. No framework or dependency manager. |
| Execution separation | A client-generated 256-bit execution secret, combined with Runtime signatures. Lighthouse retains only its SHA-256 verifier. The client knows it before Session creation, so a lost response needs no server-side plaintext escrow. |
| Sessions | One active Session per Runtime, a 60-second lease, no renewal in Pass 3. Explicit Owner approval of an exact replacement proposal; no implicit takeover. |
| Proxy boundary | Preserve Owner HTTPS on 8000. Add internal-only Runtime HTTPS on 8001 requiring the exact pinned Caddy client leaf through TLS verification. Two listeners in one backend process; no additional published backend port. A loopback-only Caddy binding supports KEVEN-local Runtimes without widening LAN firewall scope. |
| Owner recovery — approved decision | Every exceptional Owner recovery advancing the protected epoch retires all previously issued Runtime authentication keys and Machine certificates, invalidates Runtime Sessions/outstanding enrollment, and requires explicit reactivation, new Machine certificates and fresh Runtime enrollment, even without database restoration. Routine login/logout/fresh verification do not trigger this. Reuse protected control/epoch and public recovery inventory; no second recovery credential or Runtime epoch. |
| Delivery | One Dot feature branch/PR to `development`, with internal dependency-ordered slices and source review. No production enrollment, Connector, heartbeat, assignment or messaging work. |

Approval includes the concrete policies, routes, custody levels, persistence and
acceptance obligations below. A failed platform prerequisite or architectural
conflict returns to Codex/Craig; it does not permit weaker verification or a custom
cryptographic protocol.

## 2. Threat model and authority boundaries

Protect independent Owner authority, Runtime keys, Machine identity, execution
Sessions, current revocations and attributable history. Caddy, the backend,
deployment administrator and the existing trusted local Craig/Codex/Dot environment
are trusted components. Remote callers and their headers/bodies are untrusted.
A valid Machine certificate alone authorizes neither a Runtime nor the Owner.

| Threat | Required control and limit |
| --- | --- |
| LAN caller invents a Machine UID or certificate header | Caddy verifies client CA and allowed leaf; overwrites the fingerprint; backend accepts it only on the authenticated Runtime listener. |
| Loopback caller impersonates Caddy | Owner listener has no Runtime routes; Runtime listener requires Caddy's exact client certificate. IP, Host and network membership confer no identity. |
| Valid Machine tries another Runtime | Current Runtime-to-Machine association, exact registered key, challenge and proof are checked together. |
| Replay, changed target/body, cross-installation proof | Signed coverage, configured external origin/audience, one-use server nonce and final transactional challenge consumption. |
| Another execution has the same persistent Runtime key | It cannot recover a Session without the original execution secret. A different operation cannot displace an active Session. Same-account compromise is outside containment guarantees. |
| Lost response or unknown PostgreSQL commit | Recover the original durable operation with fresh proof and its execution binding; never repeat the authority change blindly. |
| Revocation races an authenticated request | Installation and Registry serialization, exact-key/association/certificate checks and fresh database time in the consequential transaction. |
| Historical backup revives revoked authority | External recovery latch before replacement; matching current epoch; independently retained trust inventory; blanket old-credential retirement before ready state. |
| Credential leakage or failure-audit flooding | No raw request/signature diagnostics; native one-time token display; bounded attempts, bodies, outstanding challenges and failure accounting. |
| Host administrator or compromised trusted local Agent | No guarantee against same-account memory/file inspection, hostile administrators, all-anchor rollback or external work continuing outside Lighthouse. No additional Windows account/session is required. |

Fencing denies obsolete Lighthouse authority; it does not stop an old physical
process or revoke its unrelated GitHub/provider credentials. This pass does not
prove that an authenticated Agent is useful, connected to its LLM context, or busy.

## 3. Protocol and platform custody

### 3.1 Selection and profile

Select [HTTP Message Signatures](https://www.rfc-editor.org/rfc/rfc9421.html) and
[Content-Digest](https://www.rfc-editor.org/rfc/rfc9530.html). They provide standard
message signing and body-integrity representations. This is an application profile
of those standards, not a new signature format. Reject DPoP for this increment:
[RFC 9449](https://www.rfc-editor.org/rfc/rfc9449.html) is an OAuth proof mechanism
and does not protect general request bodies/headers. A signed JWT challenge alone
would require additional request-binding rules and another token surface.

Use the maintained [library](https://github.com/pyauth/http-message-signatures/tree/v3.0.0)
for canonicalization, Structured Fields, digest verification and ECDSA verification.
Its `prepare()`/`apply()` interface supports an external native signer; never export
a CNG key to satisfy a library's software-key interface. Use its standard ECDSA
DER conversion when a platform returns DER rather than fixed-width `r || s`.

The following are Lighthouse policy choices, not guarantees supplied by a library:

| Element | Mandatory profile |
| --- | --- |
| Signature | Exactly one signature, label `runtime`, signed tag `lighthouse-runtime-v1`, algorithm `ecdsa-p256-sha256` only. No key discovery URL or algorithm negotiation. |
| Required covered components | `@method`, `@authority`, `@target-uri`, `content-type`, `content-digest`, `lighthouse-runtime`, `lighthouse-machine-certificate`; also `authorization` for Session creation/replacement/recovery/inspection. |
| Signed parameters | Require `created`, `expires`, `nonce`, `keyid`, `alg`, `tag`; verify the library's returned coverage, not merely a true signature result. |
| Body | Exact bounded UTF-8 JSON bytes; `Content-Type: application/json`; one SHA-256 Content-Digest. Reject content encoding, trailers, conflicting/ambiguous field values and unknown body fields. No canonical-JSON invention. |
| Identifiers | Canonical nonzero UUIDv4s for new persistent operations; exact Runtime/key/association/certificate/challenge identifiers. Candidate public-key fingerprints identify enrollment recovery before the key UID is known. |
| Audience | Body binds installation UID, current Owner authority epoch and `urn:lighthouse:installation:<uid>:runtime:v1`; signed target binds the configured HTTPS origin. No caller-selected verification origin. |
| Machine binding | Client signs its own public leaf fingerprint; Caddy discards that supplied value and substitutes the fingerprint from mTLS. Backend verifies that substituted value and the exact challenge/certificate binding. |
| Freshness | Server-generated 256-bit nonce, challenge UID, exact purpose/operation/key/certificate/association and 60-second deadline. Challenge response supplies server time; clients need not rely on their own clock for signature timestamps. |
| Replay | Final transaction consumes the exact nonce once. A new proof for operation recovery uses a new recovery challenge linked to the original operation/challenge. Replaying an old signature is not a recovery mechanism. |
| Session request | Body also binds exact Session UID and effective fence `(authority_epoch, counter)`. Authorization carries the execution secret, covered by the signature. |

The Runtime header is a claim until proof succeeds. Validate identifiers in both
the signed body and headers for equality. Only public registered key bytes enter
the resolver; do not accept arbitrary `jwk`, remote `jku`, alternate algorithms,
multiple signatures or an unsigned component as authoritative.

Read control and key/challenge metadata in a short scope, release its connection,
then verify crypto outside SQL. In the final scope lock and re-read all mutable
authority, confirm the same public key/proof binding and consume the challenge.
Obtain `clock_timestamp()` after serialization locks; recheck signature bounds,
challenge, lease, enrollment, certificate and Owner-approval expiry there. Library
wall-clock checks are supplementary and must not substitute for this final check.

### 3.2 Key algorithm and supported custody levels

Use a distinct P-256 key per Runtime. Register canonical public SPKI DER, its
SHA-256 fingerprint and algorithm. Validate curve/point and reject duplicate public
keys across Runtimes, including retained key history and recovery retirements.
The backend never receives private Runtime or Machine key material.

| Platform | Selected boundary and assurance |
| --- | --- |
| Windows | CNG Microsoft Software Key Storage Provider, user-scoped persisted ECDSA P-256 signing key with export policy zero. Native NCrypt/.NET CNG signing; verify private export fails. This is OS-protected software custody, not TPM attestation or hostile same-account isolation. |
| Windows Machine TLS | Use Schannel/Windows certificate-store handles, e.g. the test client's .NET HttpClient certificate collection. Python/OpenSSL PEM loading is not a way to use a non-exportable Windows Machine key. Preserve Tauri's existing Owner transport separately. |
| macOS | A native SecKey signing adapter using Keychain, preferring Secure Enclave P-256 where available. Declare hardware assurance only when actually verified on that platform; no macOS acceptance is claimed here. |
| Linux desktop | Cryptography P-256 signing with a user-owned 0700 directory and 0600 private key; optionally protect an encryption password with Secret Service. Software-key custody remains exportable. |
| Headless Linux | Explicit protected local filesystem custody under its operating account; no desktop keyring dependency, silent store fallback or hardware claim. A hardware signer can later satisfy the same signing contract after separate verification. |

Apple's [Secure Enclave guidance](https://developer.apple.com/documentation/security/protecting-keys-with-the-secure-enclave)
supports the P-256 choice. [Secret Service](https://specifications.freedesktop.org/secret-service/latest-single/)
stores secrets; it is not a remote signing API. Windows
[export-policy properties](https://learn.microsoft.com/en-us/windows/win32/seccng/key-storage-property-identifiers)
distinguish non-exportable software custody from hardware-backed protection.
Do not add a cross-platform keyring library or implement untestable macOS hardware
support merely to populate a platform matrix. Implement Windows and Linux test
signing paths now; preserve a documented native signer contract for future consumers.

### 3.3 Pass 4 client contract

The [provider-independent Runtime client contract](agent-registry-runtime-client-contract.md)
defines signing, Machine TLS transport, challenge/proposal handling, Session
creation/replacement and lost-response recovery. Pass 3 supplies the backend and
test harness conformance evidence. Pass 4 consumes this boundary; no production
Codex/Dot adapter, Connector lifecycle or provider SDK is implemented in Pass 3.

## 4. Enrollment and one-time presentation

1. Owner registers the Agent, pending Runtime and intended current Machine
   association using the existing Registry. The Machine must have an active
   application certificate. No ProjectRole is required.
2. An exact fresh Owner operation issues an enrollment authorization: independent
   UID, purpose, Runtime, Machine, association, epoch and 15-minute expiry. Generate
   32 random bytes; store only a constant-time SHA-256 verifier.
3. Return the credential once to the native Rust broker. A native transient modal
   shows intended Runtime/Machine/expiry and an explicit copy action. React receives
   public status only. No Web Storage, ordinary React state, logs or later GET can
   recover the credential. Lock/close discards it. Clipboard use is explicit,
   requests exclusion from history/cloud, and best-effort clears only its own
   still-matching value; it cannot guarantee other local software did not read it.
4. Runtime generates its own key and application operation UID. Over Machine mTLS
   it submits the credential and public key to `/runtime/v1/enrollments`.
5. Under serialization, consume the unexpired authorization and insert exactly one
   candidate key and durable operation, atomically with audit. Consumption does not
   activate a Runtime. Invalid or competing key submissions cannot repurpose it.
6. Request a bound challenge, then sign `/runtime/v1/enrollments/complete` using
   that candidate key. Revalidate lifecycle, exact association/certificate, epoch,
   original enrollment deadline and operation; consume proof and activate the key
   and pending Runtime together with the durable result and audit.
7. A lost candidate-upload response is reconciled using the original operation UID
   and candidate fingerprint on the same Machine; a fresh candidate-key proof is
   required for recovery. No other candidate/key/Runtime can reuse the operation.
   Completion retries recover the original result, never consume a new token.
8. Ordinary Session authentication follows separately. A key's presence alone
   does not establish a Session or operational availability.

Only one live enrollment/candidate is admitted per Runtime/purpose. Expiry,
revocation, suspension, retirement or association closure invalidates incomplete
authorization. A consumed credential remains consumed. An initial Owner issuance
response lost before display has no secret retrieval path: reconcile the Owner
receipt and explicitly revoke/reissue if needed. Runtime-side response loss does
not require routine Owner intervention.

## 5. Runtime Sessions, replacement and durable recovery

Before requesting a Session, the client creates 32 random bytes for that execution
and retains them through transport retries. Send canonical base64url in
`Authorization: Bearer <execution-secret>`, **together with** the registered
Runtime signature covering that header. It is not sufficient by itself. Keep the
secret out of URLs, bodies, process arguments, ordinary files and diagnostics.
Only the SHA-256 verifier enters the durable operation/Session. Never return the
secret from Lighthouse; the client already has it.

Session creation binds the operation UID, original challenge UID, exact Runtime,
key, certificate, Machine association, epoch and execution verifier. Lock current
state, expire any past-lease active row, reject a different live execution, advance
the Runtime's counter and create one 60-second Session with audit/result atomically.
An execution verifier cannot be reused by a different authentication operation.

### Session challenge and proposal contract

The client creates its operation UID and execution secret **before** requesting a
Session challenge. The challenge request sends the execution verifier, purpose,
Runtime/key/association/certificate identifiers and operation UID over Machine
mTLS. It never sends the plaintext execution secret in the body. Issuance may
record a bounded **unproven operation proposal**, but creates no RuntimeSession,
reserves no active Session slot, advances no fence and proves no Runtime identity.
Use a 15-minute proposal deadline; individual challenges remain at most 60 seconds.

After obtaining the existing installation/Registry locks, the server samples fresh
PostgreSQL time and supplies these exact typed values in the no-store response:

| Response field | Meaning |
| --- | --- |
| `challenge_uid`, `nonce`, `issued_at`, `expires_at` | Durable one-use challenge, server nonce and server-provided signing times; no client-clock inference. |
| `purpose`, `operation_uid`, `runtime_uid`, `authentication_key_uid`, `machine_certificate_uid`, `association_uid`, `audience` | Exact operation and authority binding. |
| `expected_session_uid` | UID of the persisted active-slot Session observed under serialization, or explicit null if none; an expired-but-not-yet-closed slot is still identified. |
| `expected_session_lease_expires_at` | That row's observed lease deadline, or explicit null. The final transaction evaluates its current expiry again; this observation is not a promise of continued validity or a lease-version CAS. |
| `expected_fence` | Current effective Runtime fence `{authority_epoch, counter}` under the same serialization. |
| `proposed_session_uid` | Server application-generated UUIDv4 for the proposed new Session, allocated before signing and persisted in the operation proposal. It is not an existing or authoritative Session. |
| `proposed_fence` | Exactly `{authority_epoch: expected_fence.authority_epoch, counter: expected_fence.counter + 1}` for creation/replacement. |

First issuance stores the immutable proposal tuple and execution verifier in the
durable authentication operation. Further challenges for that operation preserve
its proposed Session UUID and expected/proposed fences; they cannot silently rebase
a stale proposal. The client validates the response against its intended operation,
then echoes these exact proposal values in the signed request body. Content-Digest
and the required RFC signature cover them, including explicit nulls. The nonce and
signing times also bind through Signature-Input. Do not allocate the Session UUID
only after verification or ask the client to guess the next fence.

In the final serialized PostgreSQL transaction:

1. Re-read the durable operation/challenge and current installation, Runtime,
   originating key, Machine/certificate and association; obtain fresh database time
   **after all relevant lock waits**. Revalidate the verified proof binding,
   execution verifier, epoch,
   challenge/proposal deadlines and any replacement approval against current state.
2. Match the signed proposal tuple exactly to the stored tuple. Require the
   current Runtime fence and active-slot Session UID to equal the expected
   values; evaluate the actual current lease with fresh time. A fence change,
   different Session/association/key, expired challenge or
   revoked authority rejects the proposal; never recompute and accept a different
   proposed fence or Session UUID on the client's behalf.
3. For creation require no currently valid Session; an identified expired slot
   may be closed. For replacement require the exact expected old Session and fresh
   Owner approval of this proposal, including proposed Session UID/fence.
4. Conditionally advance the counter from the expected value to the proposed
   value, consume the challenge, close the old slot as appropriate, insert the
   proposed Session and record outcome/audit atomically. Expiry plus creation in
   this one transition uses one counter advance. A prior separately committed
   invalidation changes the expected fence and makes this proposal stale.

The observed lease field is signed context, not an immutable comparison against
later heartbeat updates when Pass 4 exists. Creation must still have no valid
current lease; replacement must still target the same Session/fence and approved
proposal. This preserves final authority checks without invalidating an otherwise
valid replacement solely because its old Session renewed normally.

A stale proposal returns a sanitized conflict with no new Session or fence advance;
make its terminal failure and challenge invalidation durable before claiming it
cannot commit later. A still-uncertain outcome stays held. The failed proof cannot
be replayed to activate later. Reconcile the operation
before preparing a new operation UID. An already committed operation requires
authenticated result recovery, never another creation. Replacement re-proposal
after a source-state change requires new explicit Owner approval.

`session-replacement-proposal` challenges first authenticate the new execution's
non-authoritative proposal. After Owner approval, `session-replace` challenges
retain **that same tuple**, with a new nonce bounded by approval/proposal expiry.
For `operation-recovery`, the response instead supplies original
`result_session_uid`, `result_fence` and original lease deadline, plus a separate
current-fence observation. `proposed_session_uid` and `proposed_fence` are null:
recovery cannot propose a new Session or advance authority. Session inspection
likewise supplies the current Session/fence to sign without an increment.

Acceptance must inspect the actual pre-signing challenge, race two proposals,
cross a deadline while waiting for locks, change the current fence/key/association,
and drop a committed response. Verify exact echoing, safe stale rejection, one
Session/one counter advance, and original-result recovery without lease extension.

### Lost-response recovery

A recovery call supplies a fresh operation-recovery challenge, a new valid Runtime
signature and the original execution secret. It may return the same committed
Session UID, original fence and original expiry; it never extends that expiry.
A different secret/key/Runtime/certificate/association is denied. A changed payload
under the same operation UID is a conflict, not an upsert. Reconcile an uncertain
commit before allowing another mutation. Never log a library verification result
whose covered values include Authorization.

The v1 harness retains retry material in memory. Network loss is recoverable;
losing all local retry material in a process crash cannot reconstruct authority.
The next execution waits out the remaining 60-second lease or obtains explicit
Owner replacement. Pass 4 must preserve this distinction when adding a local
client journal; a restart must not silently impersonate an earlier execution.

### Explicit replacement

1. A separately authenticated new execution submits `mode=prepare-replacement` to
   `/runtime/v1/sessions`, identifying the exact old Session and its new operation
   and execution verifier. This records a non-authoritative proposal; the old
   Session remains active. Ordinary `mode=create` still rejects a second Session.
2. Owner reviews Runtime, key, Machine/certificate, association, old Session and
   exact proposal UID/new Session UUID/expected and proposed fences. Fresh
   verification authorizes that proposal for two minutes,
   binding the current Owner Session and epoch. No new Owner bearer goes to Runtime.
3. The intended execution proves the same key and secret with a fresh challenge.
   Final activation checks the approving Owner Session is still current and the
   approval unexpired, and CAS-checks the expected old Session under locks. It
   terminates the old Session, advances the fence, creates the new Session and
   commits one result/audit. Changed source state requires a new explicit proposal.
4. Lost activation acknowledgement recovers this operation's original result.
   Expired/revoked approval cannot be reused or silently extended.

### Fencing and retention

Persist a nondecreasing counter on AgentRuntime. Advance it for Session creation,
replacement and invalidation transitions, including key/certificate/association
and lifecycle denial. The effective fence is `(Owner authority_epoch, counter)`;
lexicographic ordering prevents restored lower counters from reusing old authority.
Require exact Session UID, original key, association, certificate, effective fence,
active parent states and unexpired lease at every consequential operation.

Keep committed Session/key/certificate/transition history and operation identifiers
permanently. Return authenticated retry results for **24 hours**; after that return
a terminal historical status/tombstone without creating authority. Retain only
verifiers needed for that window, then clear expired recovery verifiers. Failed
or expired challenges retain their identity/outcome while nonce material can be
cleared after expiry. No repeated operation UID becomes a new operation after
cleanup. Read-only inspection/recovery does not renew a lease. No heartbeat,
last-heartbeat projection or renewal endpoint is implemented in Pass 3.

## 6. Machine PKI, proxy identity and route contract

Reuse the [existing offline Owner client CA and leaf admission](caddy.md#manual-pki-and-custody).
Validate public certificate DER/chain, SHA-256 fingerprint, unique serial/issuer,
CA:false, digitalSignature, clientAuth, finite current validity and approved
Machine metadata. Store public metadata only; subject/SAN is not application
identity. Owner explicitly maps the fingerprint to a registered Machine.

Registration is distinct from Caddy admission and application activation. A
registered pending certificate can use only the certificate-probe purpose of the
challenge route. Observing that exact fingerprint through the authenticated proxy
records a recent admission witness, not Runtime authority. Owner activation needs
fresh verification and that witness within five minutes. UI shows the observation
time; it does not claim to inspect Caddy's live allowlist continuously.

Database revocation, affected Session invalidation, fencing, pending authorization
invalidation and audit commit together. Every later Runtime operation checks current
certificate state, including on an old TLS connection. Owner then removes the
public leaf and validates/reloads Caddy using existing manual procedures. A failed
reload leaves application denial intact. Record network revocation only from a
separate explicit negative probe/Owner receipt; do not claim old connections were
physically killed. Revoked leaves never reactivate; renewal registers a new leaf.

### Authenticated upstream

```mermaid
flowchart LR
    R[Runtime signer and execution secret] -->|Machine mTLS| C[Caddy exact LAN routes]
    C -->|Dedicated proxy client certificate| I[Internal Runtime HTTPS 8001]
    I --> A[Current certificate mapping and Runtime authority]
    N[Native Owner broker] -->|Existing verified HTTPS| O[Owner HTTPS 8000]
    O --> P[Existing Owner fence and Registry services]
    A --> D[PostgreSQL and atomic audit]
    P --> D
```

Use a distinct Caddy upstream client key/leaf, unrelated to Machine transport,
Runtime, Owner, Bao, backend server or CA signing keys. Owner provisions this
internal credential outside Git. Caddy receives its own client key/leaf and public
backend CA; backend receives only the allowed proxy **leaf** as client trust.

On 8001 use Python SSL `CERT_REQUIRED`, a trust store containing that leaf only,
`VERIFY_X509_PARTIAL_CHAIN` and strict certificate verification. Do not load its
issuer CA or system client trust. This pins a specific proxy certificate through
the TLS verifier and does not depend on ASGI exposing peer certificates. Different
leaves from the same issuer fail. Validate the pinned leaf's EKU/validity at startup;
rotate through a reviewed restart, not an automatic extra trusted identity.
[Python's TLS options](https://docs.python.org/3.15/library/ssl.html) and Caddy's
[upstream client authentication](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#the-http-transport)
support this shape; the isolated probe verified it on the actual pinned stack.

Use two public `uvicorn.Server.serve()` instances on supervised non-main threads
inside one process, with a main-thread signal/shutdown coordinator. Preserve one
database lifecycle owner, worker-local repository Sessions, one shutdown/disposal,
bounded joins and fail-closed startup if either listener fails. No nested competing
signal handlers, private Uvicorn `_serve()` calls or custom TLS/HTTP server. This
is outer composition, not another service container or production process.

8000 mounts only existing Owner/health routes; 8001 mounts only the Runtime route
table and safe health routes. Proxy-header processing/access logs remain disabled
on both. No route application may be accidentally mounted on the other listener.
Caddy uses verified backend TLS and its distinct client certificate for upstream
health as well. No host mapping for 8001; existing networks and 8443 source scope
remain. KEVEN-local Runtime connectivity uses the loopback Caddy path below. No
live network, firewall, router, VPN or certificate changes are authorized.

Caddy strips all caller headers, then reconstructs only Host `127.0.0.1`, derived
`Lighthouse-Machine-Certificate`, and the reviewed input fields `Signature`,
`Signature-Input`, `Content-Digest`, `Content-Type`, `Lighthouse-Runtime`,
`Authorization`. Caller-supplied identity/forwarding/Origin/Owner fields disappear.
Preserve body bytes. The verifier derives the external URL from the operator-bound
HTTPS origin plus the admitted raw target, never upstream Host or forwarding headers.
Reject ambiguous/multiple protected field values before trusting their meaning;
test HTTP/1.1 and HTTP/2 reconstruction against the library's field handling.

### KEVEN self-hosted Runtime ingress

The planned deployment adds a **Caddy-only** IPv4 loopback publication on
`127.0.0.1:<configured-Caddy-port>`, mapped to the same Caddy TLS listener and exact
route table as LAN ingress. Keep the existing explicit LAN binding/source rules.
This adds no published backend port, wildcard bind, Windows account/session,
firewall exemption or widened LAN allow rule. Implementation must verify the
actual Docker/WSL mirrored topology; configuration alone is insufficient proof.

The Windows Runtime client retains the configured Lighthouse HTTPS origin for
request authority, SNI, certificate-name validation and signed target. A fixed
operator-owned local connection binding dials that origin through the loopback
Caddy publication. It must not replace the TLS hostname with an unapproved
localhost name, change global DNS/hosts settings, disable server validation or
follow redirects to a backend. The binding permits only the configured origin
and loopback Caddy endpoint, not caller-selected destinations. .NET's
[SocketsHttpHandler](https://learn.microsoft.com/en-us/dotnet/api/system.net.http.socketshttphandler?view=net-10.0)
exposes connection selection and TLS options; actual combined behavior remains an
implementation acceptance obligation.

At the first Windows feasibility checkpoint, a test Runtime running on KEVEN in
Craig's ordinary Windows account must use its disposable non-exportable CNG
Runtime signing key and a distinct non-exportable Windows certificate-store
Machine TLS key through Schannel, demonstrating combined transport and signature
verification over Caddy. Once enrollment/Session slices exist, the assembled
acceptance must also prove enrollment, Session creation, signed inspection and
lost-response recovery over **that same Caddy path**, with no direct backend
requests. The early capability check cannot substitute for those real operations.
Use an isolated candidate stack and test-owned PKI; do not alter the running stack,
enroll an actual Agent or install production credentials.

Record actual connection destination, verified TLS name, Caddy-derived public
Machine fingerprint and authenticated proxy witness without secrets. Compare
host firewall/source scope before/after, prove missing/wrong Machine certificate
and signature failure, and show the internal backend port remains unpublished.
If this path fails without a firewall change, retain the failure and stop that
checkpoint for diagnosis; do not widen rules or substitute a backend connection.
The earlier separate CNG and Linux proxy probes do not satisfy this acceptance.

### Exact LAN admission

Only the following original targets pass. No query, encoding/case/dot-segment or
duplicate-slash alias, HEAD, arbitrary method, prefix wildcard or absolute-form
target is admitted. All routes require Machine mTLS at Caddy; health is sanitized.

| Method | Raw path | Additional backend authority |
| --- | --- | --- |
| GET | `/health/live` | Safe health; no Runtime authority inferred |
| GET | `/health/ready` | Safe PG/head readiness; no Runtime authority inferred |
| POST | `/runtime/v1/challenges` | Current Machine mapping; exact bounded purpose. Pending-certificate probe and candidate recovery are narrowly limited exceptions to active credentials. |
| POST | `/runtime/v1/enrollments` | Exact one-use enrollment/transition authorization and intended Machine binding |
| POST | `/runtime/v1/enrollments/complete` | Bound candidate-key signature; initial activation or transition proof only |
| POST | `/runtime/v1/sessions` | Registered active Runtime key signature and execution secret; authorized proposal additionally required for replacement activation |
| POST | `/runtime/v1/operations/recover` | Fresh exact-key proof and original execution secret for Session operations; exact candidate/transition proof for non-Session results |
| POST | `/runtime/v1/sessions/inspect` | Current Session, execution secret, signature, exact key/certificate/association/fence and lease; no renewal |

Keep 4 KiB health and 16 KiB Runtime body limits, 16 KiB headers, existing finite
TLS/header/body/upstream timeouts and no-store responses. Only JSON is admitted.
Initial challenge limits: 30/minute per certificate, 120/minute global, four
outstanding per Runtime/certificate and 256 global. Signature attempts: 60/minute
per certificate and 240/minute global. One-process admission bounds supplement
durable one-use constraints; restarting counters cannot replay a consumed nonce.
Failure audits use bounded accounting and no recursive failure logging. No provider
I/O, key hardware call or Caddy reload occurs during a database transaction.

### Exact native Owner additions

These are finite canonical-UUID patterns on 8000 only. Existing Registry routes
remain protected; nothing under `/api/*` is admitted through Caddy.

| Method | Path | Responsibility |
| --- | --- | --- |
| GET | `/api/runtimes/{uid}/authentication` | Enrollment/key/Session metadata and history, excluding secrets |
| POST | `/api/runtimes/{uid}/enrollment-authorizations` | Issue initial one-use authorization |
| POST | `/api/enrollment-authorizations/{uid}/revoke` | Revoke exactly that authorization |
| GET, POST | `/api/machines/{uid}/certificates` | List history / register bounded public certificate chain |
| GET | `/api/machine-certificates/{uid}` | Public metadata/admission/revocation observations |
| POST | `/api/machine-certificates/{uid}/activate` | Activate the witnessed current leaf |
| POST | `/api/machine-certificates/{uid}/revoke` | Revoke application authority atomically |
| POST | `/api/machine-certificates/{uid}/revocation-confirmations` | Record explicit external negative-probe evidence, not perform reload |
| POST | `/api/runtime-authentication-keys/{uid}/revoke` | Revoke exact key and dependent authority |
| GET | `/api/runtime-authentication-operations/{uid}` | Durable proposal/outcome and uncertain-commit reconciliation |
| POST | `/api/runtime-authentication-operations/{uid}/authorize-replacement` | Fresh approval of exact execution proposal |
| POST | `/api/runtimes/{uid}/key-transitions` | Prepare same-Machine rotation, migration or forced migration |
| GET | `/api/runtime-key-transitions/{uid}` | Candidate/proof/current state and terminal result |
| POST | `/api/runtime-key-transitions/{uid}/activate` | Fresh Owner-bound atomic activation |
| POST | `/api/runtime-key-transitions/{uid}/cancel` | Cancel uncommitted preparation, preserving history |
| POST | `/api/owner/operator/runtime-trust-inventory` | Private scoped operator export/receipt only; no ordinary Owner or Runtime credential can invoke it |

Ordinary GETs require the existing current Owner Session without idle renewal.
Every administrative POST except the private operator route uses the existing
typed native confirmation, exact-body fresh verification, one-use OwnerWriteFence
and atomic receipt/audit. Public certificate import has an explicit 32 KiB native
body bound. The operator route uses the existing distinct operation capability,
protected control and measured database binding, never a paper code over HTTP.

## 7. Rotation, migration and lifecycle

Owner prepares a durable key transition with kind, exact expected old key and
association, destination Machine/certificate, reason, epoch and 15-minute deadline.
It issues a purpose-bound one-use candidate authorization using the same enrollment
mechanics. Candidate upload/proof records `prepared`/`proven` only. A destination
association is represented in the transition until activation; do not create an
open association that competes with the existing unique slot.
Candidate-proof challenges bind the prepared destination Machine/certificate and
exact expected source association. They must not require that the destination
already be the current association, or grant ordinary Session authority there.

Fresh Owner activation locks and revalidates the original source, proven candidate,
destination lifecycle/certificate, proof deadline and operation. In one transaction:
invalidate old Sessions, advance fence, revoke the old key, close old association
if migrating, insert the new association if needed, activate the candidate, commit
transition outcome and audit. Order SQL updates before inserts to satisfy immediate
unique indexes. Same-Machine rotation retains its association UID. No new Session
is silently created; the new execution authenticates normally after activation.

Forced migration requires no signature from an unavailable old Machine. It requires
explicit fresh Owner authority, a recorded reason and independently verified
destination certificate/candidate. Its expected source may explicitly be a closed
historical association/revoked key or no current association after retirement;
validate that exact absence/state rather than requiring an active old credential.
It must not bypass an explicitly suspended Runtime or parent Agent. A failed activation leaves prior authority
unchanged. Lost responses query the original durable result and current state;
never repeat activation without reconciliation. Expired/cancelled candidates are
retired and cannot become active later.

| Existing operation | Additional atomic Pass 3 effect |
| --- | --- |
| Agent suspension | Invalidate all child Sessions, pending enrollments/transitions and advance affected fences; deny auth. Retain active keys as suspended eligibility, not usable authority. |
| Agent retirement | Above, plus revoke every child active/candidate key, including already-suspended children. Preserve history. |
| Runtime suspension | Invalidate Session, pending enrollment/transition and advance fence; retain a previously active key for explicit restoration if still eligible. |
| Runtime retirement | Above, plus permanent key revocation and existing association closure. |
| Machine suspension | Invalidate associated Sessions and candidate authorizations; advance fences; retain association/certificate/key history. |
| Machine retirement | Above, revoke its certificate authority and close its associations; Runtimes persist and require explicit destination selection. |
| Association closure/reassignment | Invalidate dependent Sessions, pending authorizations and old key authority; advance fence. Enrolled Runtime reassignment must use migration, not bypass the transition contract. |
| Key/certificate revocation or expiry | Exact dependent Sessions lose authority and pending proofs fail; no alternate active key/certificate substitutes for the Session's original identity. |
| Reactivation | No old Session or revoked credential resumes. Agent reactivation leaves children suspended. Explicit Runtime reactivation may return to active eligibility only with retained current-epoch nonrevoked key/association and eligible Machine/certificate; otherwise pending enrollment. Machine reactivation does not choose a Runtime or issue credentials. |

The Runtime reactivation rule extends Pass 2's pending-only implementation now that
keys exist; document it as a Pass 3 change. Initial association management remains
available for unenrolled Runtimes. Reject ordinary reassignment of an enrolled
Runtime and direct operators to migration. Explicit close can revoke its old
authority, after which fresh Owner enrollment on a new association is required.
No second lifecycle service or automatic re-enrollment is introduced.

## 8. PostgreSQL, serialization and application audit

Extend native domain values/errors, frozen validated service models, consuming
Protocols, concrete repositories and explicit RepositoryScope wiring. Keep protocol,
TLS/X.509 and platform adapters outside domain/services. Separate cohesive enrollment,
Runtime Session and key-transition services; share a focused current-authority
capability rather than growing RegistryService into all authentication machinery.

| Durable owner | Required records/integrity |
| --- | --- |
| `runtime_authentication_keys` | Independent UID, Runtime, public SPKI/fingerprint/algorithm, epoch, candidate/active/revoked, proof/activation/revocation metadata. One active row per Runtime; global public-key fingerprint uniqueness. |
| `machine_certificates` | Independent UID, Machine, fingerprint, serial/issuer, validity, epoch, registered/active/revoked state and admission/revocation observations. Unique fingerprint; never repurpose a certificate for another Machine. |
| `enrollment_authorizations` | Exact Runtime/Machine/association/operation/purpose/epoch; verifier, expiry and one-way consumption/revocation. One use enforced by conditional update/constraints. |
| `runtime_authentication_challenges` | Independent UID, bound purpose/operation/key/certificate/association/epoch, nonce verifier, issued/expiry/consumed outcome. Unique nonce verifier and terminal one-use transition. |
| `runtime_authentication_operations` | Independent client application-generated operation UID, immutable binding/original challenge, execution verifier, unproven/verified proposal with proposed Session UID and expected/proposed fence/slot, approving Owner authority for replacement, outcome/result and finite proposal/recovery deadlines. A proposal grants no authority. No generic job engine. |
| `runtime_sessions` | Independent UID, exact Runtime/Machine/association/certificate/key, epoch/counter, execution verifier reference, created/lease/state/termination. One active row per Runtime on stable state; no time-dependent index. |
| `runtime_key_transitions` | Independent UID, kind/source/destination/candidate/proof/authorization/expiry/reason and immutable terminal outcome. At most one unfinished transition per Runtime. |
| `runtime_credential_retirements` | Independent UID, credential kind/public fingerprint, source inventory/epoch and reason. Permanent uniqueness/deny tombstones for credentials known outside a restored backup. No private key or reusable secret. |

Use native UUID FKs, independently generated UUIDv4 primary keys, no cascaded
history deletion. Add only necessary alternate unique keys/composite FKs to enforce
that Session key, certificate and association belong to the recorded Runtime and
Machine; composite foreign keys are not composite primary keys. Persist the fence
counter on AgentRuntime, default zero for preexisting records. Preserve every
existing UID and business row. New grants permit only required inserts/reads and
specific lifecycle columns, never identity/public-key reassignment, history deletion,
TRUNCATE or DDL. Downgrade refuses nonempty authority/history tables.

Preserve the existing lock order: installation admission lock; approving Owner
Session/grant locks if applicable; existing Registry advisory lock
`(1279870792, 2)`; affected Registry/credential/operation rows in deterministic UUID
order. Operator recovery keeps its existing operator lock before the exclusive
installation guard, then takes Registry serialization. Never acquire Owner locks
after the Registry lock. Preliminary lookup may identify the approving Session,
but all bindings and deadlines must be checked again under the final locks.

Use fresh PostgreSQL time **after** those locks. Specifically update Registry's
current `_write()` path to recheck its already-held Owner fence after Registry
serialization: the present code checks it before waiting. Test grant/lease/nonce/
token/certificate expiry during lock contention. No transaction spans signer,
hardware, TLS provisioning, control-file writes or provider/vault/network calls.
No generic retry after an uncertain commit.

Extend the existing audit actor/target/kind/reason vocabulary for verified Runtime
and Machine identities; invalid proofs remain unverified claims. Add nullable typed
Runtime/Machine/key/certificate/association context where needed, preserving old
Owner rows. `session_uid` attribution must distinguish Owner and Runtime events.
Append outcome/audit before commit; audit failure rolls back authority. Failures
after rollback use a separate bounded scope with finite enumerated reasons and no
recursive logging. Retain append-only runtime-role privileges. Caddy/Bao logs are
not substitutes for these events.

## 9. Restoration and current revocation information

### Explicitly approved Owner decision — exceptional recovery

**Craig approved this policy on 2026-12-02:** every exceptional Owner recovery
that advances the protected Owner authority epoch retires **all previously issued
Runtime authentication keys and Machine certificates**, including inactive or
candidate credentials, invalidates all existing Runtime Sessions and outstanding
enrollment authorizations, and requires explicit Owner reactivation, new Machine
certificates and fresh Runtime enrollment. Previously revoked credentials remain
revoked and historical records are retained.

**This applies even without PostgreSQL restoration.** Routine Owner login, logout
and fresh verification do not trigger the policy. This is an approved architectural
decision, not an implementation preference or merely a restore-test option. It
does not authorize production provisioning, a live recovery or any operational
change; the overall implementation gate still requires Craig's separate release.

### Recovery and restoration mechanics

An epoch alone invalidates old Sessions but cannot reconstruct a revoked public
key/certificate absent from a historical backup. Add a **public trust inventory**
to the existing private operator workflow; it is evidence under the same protected
ProgramData directory/ACL and read-only backend mount, not another credential,
operator account or independently controlled recovery system.

1. Existing PREPARE-RESTORE first commits the database deny guard/audit and persists
   its external latch. No Runtime enrollment, auth, recovery or activation passes
   from the first recovery-mode request, even before any cleanup.
2. With authority fenced, the scoped operator exports current key fingerprints,
   certificate fingerprints, cumulative retirement tombstones, lifecycle/association
   identities and current public Caddy allowlist inventory. Bind installation,
   source database identity, authority epoch and exact restore intent UID. Preserve
   it atomically outside PostgreSQL/Bao backups; verify digest/readback under the
   protected directory before allowing replacement. No private key, verifier or
   enrollment secret is included. Missing/incomplete/mismatched inventory holds
   recovery closed. Never truncate an inventory to fit a response bound.
3. Keep that current protected inventory while restoring separate PG/Bao volumes.
   Do not restore an old ready control file or old Caddy allowlist. Current paper
   authority and the existing private RECOVER procedure remain mandatory.
4. Before final recovery completion, verify the inventory against protected intent
   and prior epoch outside SQL. In the recovery transaction retire all restored
   keys/certificates, invalidate Sessions/enrollments/challenges/proposals, import
   the cumulative fingerprint deny tombstones, close open associations for recovery,
   suspend identities unless their current inventory says retired, and retain
   historical facts. Reconstruct later terminal lifecycle state for records present
   in the backup. Record missing post-backup identities/audit gaps honestly; do not
   fabricate full lost history. Advance the existing Owner epoch and audit the
   reconciliation with its inventory digest/receipt before external ready state.
5. Require newly verified Owner authentication and explicit Agent/Runtime/Machine
   reactivation, new association selection, fresh Machine leaves and new Runtime
   keys/enrollment. Deny known retired fingerprints permanently. New Machine leaves
   must be issued for the new recovery generation (notBefore at/after its recorded
   recovery cutoff), with new serial/key and explicit Owner/Caddy admission.
   Earlier certificates cannot bypass a missing historical revocation by registering
   again. A normal restart, with unchanged matching ready epoch, does none of this.
6. Without restoration, private RECOVER uses its existing pending guard and scoped
   operator capability to fence authority and capture inventory before advancing
   the epoch. Bind that inventory to the protected **recovery operation UID**;
   no restore intent or database replacement is required. The same retirement,
   Session/enrollment invalidation, audit and explicit re-establishment occur
   before matching external ready state can reopen participation.

The inventory file has a strict versioned public schema, installation/source epoch/
authority-transition binding and digest, with a 4 MiB/16,384-entry upper bound.
Bind the protected recovery operation, and the exact restore intent additionally
when restoration is involved; do not require a nonexistent restore intent for
recovery without a restore. Both native
transport and backend export must enforce that bound without partial export. The protected operator
checks it against the exact fenced receipt; recovery validates it against the
protected recovery/restore binding and records its digest in the durable recovery
receipt. Changes to that adapter, private operator and receipt are one slice; no
ordinary HTTP caller may replace the inventory or claim reconciliation completed.
The private operator combines the scoped database export with public allowlist
files from the reviewed operator binding, outside SQL. The backend gets no Caddy
directory mutation rights, admin socket or signing material. A captured allowlist
is an operator observation; it does not claim that a subsequent reload succeeded.
Re-export cumulative tombstones on every later recovery. If the current database
cannot provide a verified inventory/fence, use the existing stop condition requiring
a separately reviewed all-writers-stopped recovery plan; never infer current trust
from the old backup. No second secret or Runtime-generation counter is introduced.

Do not claim protection from rollback of every host/control/inventory trust anchor.
The protected inventory is not a backup of private Runtime keys and does not undo
external actions. A restored old certificate may still reach safe mTLS health while
its Caddy leaf removal is pending; it must never regain Runtime participation.

## 10. Implementation sequence, review and acceptance

The Owner-approved policy and requested acceptance refinements are incorporated;
**implementation is not released**. Dot may implement only after Craig explicitly
releases the final documentation revision and Issue #73 gate. Use one feature branch
`dot/agent-registry-pass3` and one coherent PR against `development`; import these
design/handoff documents at their reviewed documentation SHA. Update actual
backend/frontend/Docker contracts and operator/Caddy/Registry docs with behavior,
not placeholders. Preserve the specification and archive.

| Order | Dot implementation boundary | Codex checkpoint |
| --- | --- | --- |
| 1 | Protocol models/adapters and provider-independent client test harness; internal mTLS listener composition, Caddy loopback binding, exact routes and isolated PKI tests | Verify actual KEVEN-local CNG signing plus Schannel/certificate-store Machine TLS through Caddy without firewall widening, pinning, URL/header fidelity and bounded startup/shutdown before building on them |
| 2 | Domain, repositories, Alembic after actual head, narrow grants and current-authority/fence capability | Inspect SQL constraints/lock order/UID preservation, audit rollback and post-lock time checks |
| 3 | One-use enrollment, activation, Session create/replacement, bounded recovery and native one-time credential presentation | Independently race real PG connections and drop commit acknowledgements; inspect code, not just passing tests |
| 4 | Key transitions, Machine certificates, existing Registry lifecycle invalidation and protected restore inventory/reconciliation | Verify no bypass through old association APIs and first-request/after-restart/after-reconciliation stale-credential denial |
| 5 | Owner Registry UI, full regression, documentation/evidence and final PR | Review full exact head and meaningful assembled-path negatives; Craig accepts/merges |

The initial checkpoint is a bounded feasibility gate. If a real platform/library
failure appears, retain the failing evidence, diagnose source and propose a focused
correction. Do not repeatedly expand scaffolding or bypass a guarantee to make
tests pass. No separate implementation Issue backlog or Pass 4 work is needed.

Required acceptance uses actual Python 3.15+, PostgreSQL 17, current Rust/frontend
facilities and pinned Caddy with disposable credentials. Cover every handoff §17
category: concurrent token consumption, initial/competing/replacement Sessions,
exact-key revocation, certificate denial over established TLS, lock-wait expiry,
rotation/migration/forced migration atomicity, audit failures, crashes/lost commit
acknowledgements and preserved history. Restore an actual historical PG backup
after later revocations; reject old keys/Sessions/enrollment/certificates before
reconciliation, after a new backend start during recovery and after reconciliation.
Include the post-backup credential missing from the backup but present in inventory.
Also perform exceptional Owner recovery **without any restoration**: all prior
active/candidate Runtime keys and Machine certificates, Sessions and outstanding
enrollment/transition authorizations must be denied through first request/restart
and after recovery completion. Only explicit reactivation, new certificates and
fresh enrollment restore participation. Conversely test that ordinary login,
logout and fresh verification do not advance the epoch or retire Runtime trust.
Verify the Section 5 challenge tuples and stale-proposal races, the Section 6
KEVEN-local Caddy path, and the documented client contract. A second-machine test
or two separate signing/TLS unit probes cannot substitute for the combined
KEVEN self-hosted Windows path.

On Windows verify a disposable per-Runtime CNG key, failed private export, actual
signing and backend verification, deletion, and a non-exportable Machine-key TLS
test using the native client path. No new account/session or production credential.
On Linux verify the same protocol and protected-file custody. macOS remains a
documented portability contract until tested on actual macOS; no hardware claim.
Use isolated loopback publication only where Windows fixture connectivity requires
it; never publish a test backend/storage port to the LAN or change host trust.
Windows Hello/UAC/private operator ceremonies retain their existing Owner gates.

Run inherited Owner/Registry/Project/Repo Account/GitHub, frontend/native, Caddy
deployment/proxy and real-vault tests where configured. Record exact commands,
versions, checked head, counts and every skip. Do not substitute fakes for actual
PostgreSQL/TLS/Windows signing. Carry Pass 1's unexecuted installed-app, host lifecycle,
elevated operator and combined PG/Bao restoration checks; Pass 3 does not erase them.

After implementation, Codex independently inspects final source and verifies its
actual head. Craig alone accepts/merges. Production PKI, KEVEN/Dot/Codex enrollment,
live Caddy directory/reload, production data changes and ingress cutover require a
separate concrete proposal and Craig's authorization. Stop after Pass 3 acceptance.
