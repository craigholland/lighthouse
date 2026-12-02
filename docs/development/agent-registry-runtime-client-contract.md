# Runtime client contract for Pass 3 and Pass 4

Status: approved with Craig's 2026-12-02 release of Issue #73 for bounded Pass 3
implementation/disposable tests; no implementation or production client is
supplied by this document. Production operations remain separately gated.
Date: 2026-12-02. Codex owns the design/review; Dot implements the approved Pass 3
backend and test harness. The [Pass 3 brief](agent-registry-pass3-design.md) owns
protocol policy, exact routes, Session proposals, recovery and acceptance. The
[Owner handoff](agent-registry-pass3-handoff.md) and
[Specification v2.3](../architecture/agent-registry-identity.md) remain authoritative.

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
| `RuntimeSigner.sign(prepared)` | Immutable RFC 9421 prepared signature base and fixed approved algorithm -> signature bytes | Uses the exact selected local key. Windows uses CNG; Linux uses the approved protected key. The maintained protocol library prepares/applies standard signatures and handles platform encoding conversion; do not hand-build a signing envelope or export a CNG key. |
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

Pass 4 may supply real Codex/Dot integrations through this contract after its own
authorization. It must not redefine proof, Session creation, lost-response handling,
lease/fence authority or Owner-controlled replacement to suit a provider SDK.
Any incompatibility returns for technical review rather than enabling a bypass.
