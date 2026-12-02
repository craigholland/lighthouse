# Codex / Dot Implementation Handoff
# Lighthouse — Agent Registry Pass 3
## Enrollment, Authentication & Machine Trust

**Project:** Lighthouse
**Repository:** https://github.com/craigholland/lighthouse
**Target Branch:** `development`
**Pass:** 3 of 5
**Implementation Owner:** Dot — Implementation Engineer
**Lead Engineer / Independent Reviewer:** Codex
**Project Owner / Merge Authority:** Craig

**Authorization:** This handoff authorizes the Pass 3 repository investigation and technical-design phase. Implementation is authorized only after Craig approves the resulting Pass 3 Technical Design & Security Decision Brief.

---

# 1. Mission

Implement Pass 3 of the Lighthouse Agent Registry initiative.

Pass 1 established Owner authentication, application authorization, audit and restoration recovery.

Pass 2 establishes persistent Agent, Agent Runtime and Machine identities, their lifecycle and historical Runtime-to-Machine associations.

Pass 3 establishes the cryptographic trust relationships that allow those registered identities to participate securely in Lighthouse.

The objective is to establish:

1. One-time Runtime enrollment.
2. Independent cryptographic identity for every Agent Runtime.
3. Machine authentication through mTLS.
4. Trusted Machine identity propagation from Caddy to the backend.
5. Runtime authentication through proof of possession.
6. Authenticated, expiring Runtime Sessions.
7. Session fencing and replacement.
8. Authentication operation idempotency and lost-response recovery.
9. Runtime authentication-key rotation.
10. Runtime migration between Machines.
11. Certificate registration and revocation.
12. Lifecycle integration with existing Agent, Runtime and Machine records.
13. Restoration reconciliation for Runtime credentials and authority.

The completed pass must establish an end-to-end authentication path in which Lighthouse can independently verify:

- Which Machine is communicating.
- Which Agent Runtime is communicating.
- Which cryptographic key authenticates that Runtime.
- Whether that Runtime is currently authorized.
- Whether the Runtime's Session is valid.
- Whether the Session is the current authoritative Session.
- Whether the Runtime's Machine association remains valid.

The fundamental security distinction remains:

**Machine authentication establishes the hosting Machine. Runtime authentication establishes the logical execution identity. Session fencing establishes which execution instance Lighthouse currently accepts.**

None of these establishes Owner authority.

Pass 3 must support authenticated Runtimes without requiring them to occupy a ProjectRole.

ProjectRole authorization belongs to Pass 5.

---

# 2. Authoritative Documents

Read and follow:

1. `docs/architecture/agent-registry-identity.md` — Specification v2.3.
2. `docs/development/agent-registry-roadmap.md`.
3. The final merged Pass 2 implementation and its technical documentation.
4. `docs/development/agent-registry-pass1-design.md`.
5. `docs/development/agent-registry-pass1-handoff.md`.
6. `docs/development/agent-registry-pass1-preflight.md`.
7. `docs/development/caddy.md`.
8. `docs/development/openbao.md`.
9. `docs/development/owner-operator-runbook.md`.
10. `docs/architecture/standards/README.md`.
11. `docs/architecture/lighthouse-bindings.md`.
12. `AGENTS.md`.
13. `src/backend/__ai__.md`.
14. `src/frontend/__ai__.md`.
15. `docs/development/__ai__.md`.
16. All relevant Docker, Caddy, TLS and deployment contracts.

The Agent Registry Specification v2.3 is the architectural authority.

The roadmap establishes the intended Pass 3 boundary.

The Pass 1 and Pass 2 implementations establish the actual interfaces, persistence conventions, authorization mechanisms and deployment architecture that Pass 3 must extend.

Do not invent replacement infrastructure where existing capabilities can be reused.

Do not consult `_archive/` or superseded implementation proposals.

If the implementation discovers a conflict with Specification v2.3, stop and present the conflict to Craig rather than silently modifying the architecture.

---

# 3. Stage 0 — Verify Pass 2 Completion

This prompt is intended to be used after Pass 2 has been merged.

Before doing anything else:

1. Fetch the current repository state.
2. Confirm the Pass 2 PR has been merged into `development`.
3. Record the exact Pass 2 merge commit.
4. Verify the actual current `development` head.
5. Confirm the Agent, AgentRuntime and Machine domain implementations.
6. Confirm RuntimeMachineAssociation implementation and history.
7. Confirm the actual Owner-facing Registry API.
8. Confirm the current Alembic head.
9. Review the final Pass 2 tests and documented acceptance limitations.
10. Verify the working tree is clean.

Do not assume a particular Pass 2 migration revision number.

Append migrations after the actual current Alembic head.

Suggested feature branch:

`dot/agent-registry-pass3`

Do not implement against an outdated checkout.

Do not reset or overwrite existing work.

Do not modify `main` or commit directly to `development`.

If Pass 2 has not been merged, stop.

---

# 4. Stage 1 — Mandatory Pass 3 Technical Design & Security Decision Brief

Before implementation, Codex must investigate and resolve the outstanding technical decisions required to implement Pass 3 securely.

This is an explicit roadmap dependency.

The roadmap requires reviewed Runtime signing, authentication, recovery and proxy transport contracts before implementation.

Dot must not begin substantial implementation until Craig approves this design brief.

The brief must cover the following.

## 4.1 — Runtime Authentication Protocol

The architecture requires asymmetric proof of possession using an established cryptographic protocol.

Select and justify the actual protocol.

Evaluate appropriate established approaches, potentially including:

- HTTP Message Signatures.
- DPoP or another suitable proof-of-possession protocol.
- An established challenge-response protocol.

These are candidates for evaluation, not pre-approved implementation choices.

The selected protocol must establish:

- Runtime identity.
- Registered public-key identity.
- Fresh challenge.
- Challenge expiration.
- Nonce uniqueness.
- Audience validation.
- Signature verification.
- Algorithm restrictions.
- Replay prevention.
- Request integrity.
- Session establishment.
- Session identity and fencing.
- Key revocation.

Specify exactly which request components are authenticated.

Where applicable, include:

- HTTP method.
- Request authority.
- Request target.
- Body digest.
- Timestamp.
- Nonce.
- Challenge identifier.
- Runtime identifier.
- Key identifier.
- Audience.
- Session identifier.

Do not invent a custom signing envelope or cryptographic protocol.

Use maintained libraries and established standards.

Document how the chosen protocol can be consumed by future Runtime Integrations without binding Lighthouse to a specific LLM provider or Agent framework.

The authentication protocol must not depend on Codex App Server or a particular Dot implementation.

## 4.2 — Runtime Key Algorithms and Local Custody

Select and justify the Runtime public/private key algorithm.

The implementation must account for:

- Windows CNG.
- macOS Keychain/Secure Enclave where supported.
- Linux Secret Service or appropriate protected local storage.
- Headless Linux deployment.
- Non-exportable signing keys where supported.
- Cross-platform compatibility.
- Key rotation.

The following rules are mandatory:

- Every Runtime owns an independent key pair.
- Private keys remain on the Runtime's Machine.
- Private keys never enter PostgreSQL.
- Private keys are never transmitted to Lighthouse.
- Public keys are registered with Lighthouse.
- Multiple Runtimes on the same Machine use independent keys.

Python keyring may be used as a supporting library, but a password-store interface must not be mistaken for a cryptographic signing API.

### Windows workflow

Preserve Craig's existing Windows workflow on KEVEN.

Do not introduce:

- Separate Windows accounts.
- Separate Windows logon sessions.
- Separate desktops.
- Mandatory isolated workers.
- Mandatory VMs.
- Additional OS identities.

Codex and Dot remain trusted local Agents under Craig's existing Windows account.

Use CNG-backed protected signing where appropriate.

Do not claim that same-account processes are isolated from one another or that Lighthouse can contain a hostile process with the Owner's existing Windows privileges.

The goal is independent Runtime key identity and protected local credential handling, not hostile-process containment.

## 4.3 — Session Credential and Lost-Response Design

Resolve the relationship between:

- Runtime authentication key.
- Authentication challenge.
- Durable authentication operation.
- Runtime Session.
- Session credential or proof-of-possession mechanism.
- Fencing token.

The design must support lost-response recovery.

Consider:

1. Runtime authenticates.
2. Lighthouse commits the new Runtime Session.
3. The response is lost.
4. Runtime retries the same authentication operation.
5. Lighthouse recognizes the same operation and recovers its result.

The retry must not:

- Create a second Session.
- Silently replace the first Session.
- Require Owner intervention routinely.
- Permit a different key to reuse the operation.
- Permit a competing execution to displace the current Session.

Do not persist plaintext reusable Runtime bearer secrets merely to support retries.

Explain how the original Session can be recovered or re-established safely after an uncertain response.

Apply the same requirements to explicit Session replacement.

Define durable operation states and finite replay/result retention without deleting required historical identity or audit information.

## 4.4 — Machine Certificate Architecture

Use the existing Lighthouse PKI and Caddy mTLS architecture.

Inspect the actual:

- Machine client CA.
- Client certificate profile.
- Caddy client authentication.
- Allowed-client certificate directory.
- Certificate revocation procedures.
- Existing backend HTTPS configuration.
- Compose network topology.

Machine certificates remain independent of:

- Runtime public/private keys.
- Owner authentication.
- OpenBao credentials.
- Database credentials.

The Machine certificate identifies only the Machine's transport credential.

It does not identify a particular Agent Runtime.

The Owner-controlled client CA signing private key remains offline and outside containers, images, Git and application storage.

Caddy receives only:

- The public Machine client CA certificate.
- Public allowed Machine leaf certificates.
- Its own narrowly scoped proxy credentials as required for upstream authentication.

No CA signing private key enters Caddy.

No automatic PKI signing service is authorized.

The certificate issuance and provisioning process remains Owner-controlled and must be documented.

## 4.5 — Trusted Caddy-to-Backend Identity Propagation

This is a mandatory security design decision.

Caddy currently terminates Machine mTLS.

The backend must receive the verified Machine certificate identity through an authenticated proxy boundary.

The existing Caddy configuration currently strips caller headers and admits only two health routes.

Pass 3 will need to extend that route boundary.

The proposed trust chain is:

```text
Machine Runtime
    |
    | Machine mTLS certificate
    v
Caddy
    |
    | Verify certificate
    | Derive SHA-256 fingerprint
    | Remove caller-supplied identity headers
    |
    | Authenticated Caddy-to-backend connection
    v
Lighthouse Backend
    |
    | Verify Caddy identity
    | Validate trusted fingerprint
    | Resolve active MachineCertificate
    | Resolve Machine identity
    v
Runtime Authentication
```

The backend must not accept a caller-supplied `machine_uid` or certificate fingerprint as proof of Machine identity.

The backend must be able to distinguish an authenticated Caddy upstream request from a direct loopback request.

A trusted identity header by itself is insufficient.

A Docker network, source IP, Host header, Origin header or localhost address is insufficient.

### Required investigation

Evaluate:

- A dedicated internal runtime-ingress listener requiring Caddy's client certificate.
- A single listener with optional client-certificate verification and an independently verified peer identity.
- Another equivalently strong, explicitly authenticated proxy boundary.

A separate internal listener is a reasonable candidate because it can preserve the existing direct native Owner endpoint without allowing direct callers to forge Machine identity.

The selected design must demonstrate:

1. Caddy can authenticate to the backend.
2. The backend verifies the Caddy identity.
3. The backend trusts the Machine fingerprint only on that authenticated path.
4. Native Owner requests continue working.
5. Direct loopback callers cannot forge a Machine identity.
6. Caller-supplied forwarding and identity headers are removed.
7. Runtime authentication cannot be reached through an unauthenticated direct backend path.

Use a dedicated Caddy-to-backend identity and trust relationship.

Do not reuse:

- Machine client certificates.
- Owner WebAuthn credentials.
- OpenBao credentials.
- Backend server private keys.
- CA signing keys.

The Caddy-to-backend proxy identity is not a Machine identity.

Verify the selected approach against the actual pinned Caddy, Python and Uvicorn versions.

Do not assume support for a TLS feature or ASGI extension without proving it.

## 4.6 — Runtime Authority and Restoration

Pass 3 extends Pass 1's protected restoration architecture.

The existing external Owner control record and restoration gate remain authoritative.

Do not create an unrelated second recovery system.

The design must establish how Runtime authentication authority remains revoked across historical PostgreSQL restoration.

Specifically:

- Old Runtime Sessions must not resume.
- Previously revoked Runtime keys must not become active.
- Pending enrollment authorizations must not become valid again.
- Consumed enrollment authorizations must not become reusable.
- Revoked Machine certificates must not regain application authority.
- Historical Runtime and Machine records remain preserved.

Determine how current Runtime revocation information is preserved or reconstructed independently of historical PostgreSQL state.

Evaluate whether the existing authority epoch can support this safely or whether a separate Runtime trust/restoration generation is necessary.

Do not introduce an additional epoch without explaining its purpose, lifecycle and relationship to the existing Owner authority epoch.

The first request after restoration startup must already reject obsolete Runtime credentials.

Recovery remains fail-closed until reconciliation completes.

## 4.7 — Migration and Key Rotation

Confirm the unified preparation/activation contract from Specification v2.3 Section 8.

Define the durable operation states and locking policy.

The design must cover:

- Same-Machine Runtime key rotation.
- Cross-Machine Runtime migration.
- Candidate key registration.
- Proof of possession.
- Destination Machine verification.
- Candidate Machine association.
- Session invalidation.
- Fencing-token advancement.
- Old-key revocation.
- Atomic activation.
- Lost-response reconciliation.
- Forced migration when the old Machine is unavailable.

Preparation must not grant operational authority.

Activation must not permit overlapping old and new authority.

## 4.8 — API and Caddy Route Contract

Produce an exact route/method list for the Runtime API.

Separate:

1. Owner administrative routes.
2. Machine-authenticated Runtime routes.
3. Runtime-authenticated operations.
4. Public sanitized health routes.

Owner administration remains on the existing native desktop/backend path.

Owner routes must not become publicly available through Caddy.

Runtime routes must require the intended Machine and Runtime authentication boundaries.

Caddy must preserve:

- Existing `GET /health/live`.
- Existing `GET /health/ready`.
- TLS and mTLS requirements.
- Exact raw request-target matching.
- Caller-header stripping.
- Host restrictions.
- Request-size limits.
- Timeouts.
- Sanitized access logging.

Only explicitly enumerated Runtime methods and paths may be added.

Do not expose `/api/*` broadly.

Do not expose Project, Repo Account, GitHub, Owner or future Communication Core functionality through the Caddy LAN ingress.

Remote VPN remains out of scope.

## 4.9 — Technical Design Deliverables

Produce:

1. Selected Runtime signing/authentication protocol and rationale.
2. Runtime key algorithm and platform custody design.
3. Enrollment protocol sequence.
4. Session creation and replacement protocol.
5. Durable lost-response recovery design.
6. Machine certificate lifecycle.
7. Caddy-to-backend authenticated trust architecture.
8. Exact Runtime API route allowlist.
9. Runtime authority and restoration design.
10. Key rotation and migration transaction design.
11. PostgreSQL persistence/constraint proposal.
12. Lifecycle invalidation matrix.
13. Test and acceptance matrix.
14. Dependency and platform compatibility results.
15. Identified implementation risks and deferred decisions.

**Stop after producing this brief. Do not modify application code or migrations until Craig approves the technical design.**

---

# 5. Stage 2 — Implementation Authorization After Design Approval

Once Craig approves the Pass 3 Technical Design & Security Decision Brief, Codex shall assign Dot the implementation work using this handoff.

Dot owns implementation.

Codex remains Lead Engineer and independent reviewer.

The following sections establish the implementation boundary.

# 6. Runtime Enrollment

Implement the Owner-controlled one-time Runtime enrollment protocol.

## 6.1 — Enrollment Authorization

Only the authenticated Owner may issue enrollment authorization.

An authorization must be:

- Cryptographically random.
- At least 256 bits of entropy.
- Single use.
- Bound to exactly one Runtime.
- Bound to the intended Machine and current RuntimeMachineAssociation.
- Bound to a durable enrollment operation.
- Short-lived.

Use a 15-minute initial expiration, as specified in v2.3, subject to the approved technical design.

Store only a secure verifier/hash in PostgreSQL.

Never store plaintext enrollment credentials.

Never log enrollment credentials.

Never include them in ordinary API responses or persistent frontend state.

The Owner receives the credential once through the approved native administrative workflow.

It must not be retrievable later as plaintext.

The Owner provides the enrollment credential and Lighthouse address to the intended Runtime.

Enrollment issuance, revocation and consumption require attributable audit events.

Issuing and revoking enrollment authorizations require the existing Owner authentication and appropriate fresh verification.

## 6.2 — Enrollment Protocol

The approved conceptual sequence is:

1. Owner creates Agent.
2. Owner creates Runtime.
3. Owner associates Runtime with an eligible Machine.
4. Owner establishes the Machine certificate through the approved PKI process.
5. Owner registers/activates the Machine certificate in Lighthouse.
6. Owner issues one-time Runtime enrollment authorization.
7. Runtime generates its own key pair locally.
8. Runtime presents its Machine certificate through Caddy.
9. Runtime submits the enrollment authorization and public key.
10. Lighthouse validates Runtime, Machine, association and authorization.
11. Lighthouse consumes the enrollment authorization atomically.
12. Lighthouse records the candidate Runtime public key.
13. Runtime proves possession of the private key.
14. Lighthouse activates the verified Runtime key.
15. Enrollment operation is recorded as complete.
16. The Runtime can subsequently authenticate through its registered key.

The exact request sequence must follow the approved technical design.

## 6.3 — Enrollment Integrity

Verify:

- Token expiry.
- Single-use consumption.
- Replay rejection.
- Concurrent consumption.
- Wrong Runtime rejection.
- Wrong Machine rejection.
- Wrong RuntimeMachineAssociation rejection.
- Invalid public key rejection.
- Proof-of-possession failure.
- Revoked authorization rejection.
- Suspended/retired parent rejection.
- Lost-response recovery.
- No private-key transmission.
- No secret leakage.

A consumed token must never authorize another Runtime or public key.

A retry of the same enrollment operation must safely reconcile the original result.

It must not silently create a second key or consume another authorization.

## 6.4 — Enrollment and Lifecycle

An enrollment authorization must cease to be usable if:

- Runtime is suspended or retired.
- Parent Agent becomes suspended or retired.
- Target Machine becomes suspended or retired.
- Target RuntimeMachineAssociation is closed or replaced.
- Authorization expires.
- Owner revokes authorization.

All relevant state must be checked at the consequential database transaction boundary.

---

# 7. Runtime Cryptographic Identity

## 7.1 — RuntimeAuthenticationKey

Implement a first-class representation of Runtime authentication keys.

Each key belongs to exactly one Runtime.

At minimum, retain:

- UUID `uid`.
- Runtime UUID.
- Public key.
- Algorithm identifier.
- Public-key fingerprint or equivalent identifier.
- Key lifecycle state.
- Creation timestamp.
- Activation timestamp.
- Revocation timestamp.
- Revocation reason where appropriate.

Use the approved design's exact representation.

Key lifecycle should distinguish:

- Candidate.
- Active.
- Revoked.

A Runtime must have no more than one authoritative active authentication key under the approved key lifecycle.

A candidate key has no operational authority.

A revoked key cannot be reactivated.

Historical key records are preserved.

## 7.2 — Private-Key Protection

Private keys remain on their Runtime's Machine.

Implement the approved signing/key-provider contract.

Use platform-native protected key facilities where supported.

The implementation must distinguish:

- Exportable software key.
- Protected filesystem key.
- Non-exportable OS key.
- Hardware-backed key where actually available.

Do not claim hardware backing or non-exportability without verification.

Each Runtime has its own key pair, even when multiple Runtimes operate on KEVEN.

Preserve the trusted local Agent model.

No separate Windows accounts or logon sessions.

Do not claim hostile-process isolation between Codex and Dot.

## 7.3 — Public-Key Verification

The backend validates proof of possession through the selected established protocol.

Requirements:

- Explicit algorithm allowlist.
- Public-key validation.
- Signature validation.
- Freshness.
- Challenge binding.
- Audience validation.
- Request integrity.
- Replay prevention.
- Key status validation.
- Runtime and Machine eligibility.

Never accept a Runtime UUID, key fingerprint or Machine UID alone as authentication.

Never allow a caller to choose an unsupported algorithm or bypass signature verification through request metadata.

---

# 8. Machine Certificate Trust

## 8.1 — MachineCertificate

Introduce a domain-owned Machine certificate identity.

At minimum:

- UUID `uid`.
- Machine UUID.
- SHA-256 certificate fingerprint.
- Serial number.
- Issuer metadata.
- Validity period.
- Certificate lifecycle state.
- Registration timestamp.
- Revocation timestamp.

A Machine may have historical certificate records.

Do not store private certificate keys.

Do not store CA signing keys.

Do not make certificate fingerprint the Machine primary key.

Do not trust a certificate subject, SAN or claimed Machine UID as an application identity without verifying the certificate fingerprint and its database association.

## 8.2 — Existing PKI

Reuse the existing Owner-controlled Machine client CA.

The certificate profile must be verified:

- CA false.
- `clientAuth` EKU.
- Digital signature key usage.
- Unique serial.
- Finite validity.
- Approved Machine identity metadata.
- Correct certificate chain.

CA signing keys remain offline and Owner-controlled.

No automated certificate issuance service.

No CA signing key in:

- Caddy.
- Backend.
- PostgreSQL.
- OpenBao.
- Git.
- Container images.

The existing Caddy allowed-client directory remains externally managed and read-only to Caddy.

Do not give the backend access to Caddy's private administrative socket merely to automate certificate changes.

Document the Owner-operated certificate installation and revocation procedure.

## 8.3 — Certificate Registration

Implement Owner-authorized registration and lifecycle management for Machine certificates.

The workflow must distinguish:

- Certificate issued.
- Certificate pending registration.
- Certificate admitted by Caddy.
- Certificate active in Lighthouse.
- Certificate revoked.
- Certificate expired.

A certificate accepted by Caddy is not automatically an authorized Machine in Lighthouse.

A certificate record in PostgreSQL is not automatically admitted by Caddy.

Both boundaries must agree before Machine participation is accepted.

The precise activation sequence must follow the approved technical design.

## 8.4 — Machine Identity Resolution

On each Runtime ingress request:

1. Caddy verifies Machine client mTLS.
2. Caddy derives the SHA-256 fingerprint from the verified client certificate.
3. Caddy removes caller-supplied identity headers.
4. Caddy forwards the trusted fingerprint using the exact approved header contract.
5. The backend verifies the authenticated Caddy-to-backend connection.
6. The backend resolves the fingerprint against MachineCertificate.
7. The backend verifies certificate and Machine lifecycle state.
8. The backend resolves the current RuntimeMachineAssociation.
9. The backend independently verifies Runtime identity.

The application must never accept a caller-supplied Machine UID as proof.

## 8.5 — Certificate Revocation

Certificate revocation must fail closed.

The database-level MachineCertificate revocation and Runtime authority invalidation must commit atomically with their application audit records.

After application revocation:

- Existing Runtime Sessions associated with the certificate lose authority.
- New Runtime authentication through that certificate is rejected.
- Requests over already-established TLS connections are rejected by backend authorization.

Caddy's allowed-client leaf must subsequently be removed and its configuration reloaded using the existing approved operator process.

A failed Caddy reload must not restore application participation.

Do not claim network-level revocation succeeded until the reload and certificate rejection have been verified.

Document the distinction between:

- Application-level authority revocation.
- Caddy network-admission revocation.
- Existing TLS connection termination.

An existing TLS connection may remain physically open, but it must not continue exercising Lighthouse authority.

## 8.6 — Certificate Expiration

Expired or not-yet-valid certificates must not establish Machine identity.

Test actual Caddy certificate verification and backend application mapping.

Do not depend solely on the UI displaying an expiration date.

---

# 9. Runtime Authentication and Sessions

## 9.1 — Runtime Authentication

Implement the selected proof-of-possession protocol.

The authentication process must independently verify:

- Current Agent state.
- Current Runtime state.
- Current Machine state.
- Current RuntimeMachineAssociation.
- Current MachineCertificate.
- Current RuntimeAuthenticationKey.
- Challenge validity.
- Authentication operation identity.
- Proof of possession.

An unassigned Runtime is permitted to authenticate.

Authentication does not establish ProjectRole membership or permissions.

## 9.2 — RuntimeSession

Implement a first-class RuntimeSession.

At minimum:

- UUID `uid`.
- Runtime UUID.
- Machine UUID.
- RuntimeMachineAssociation UUID.
- MachineCertificate UUID or verified certificate identity.
- Exact RuntimeAuthenticationKey UUID.
- Fencing token.
- Creation timestamp.
- Lease expiration timestamp.
- Session lifecycle state.
- Termination timestamp and reason.

A Session must retain the exact authentication key under which it was established.

It must not merely check whether the Runtime currently has some active key.

A Session authenticated using a revoked key must be rejected even if a replacement key exists.

## 9.3 — One Active Session

A Runtime may have no more than one active Session.

Enforce this through PostgreSQL integrity constraints and transactional serialization.

An unsolicited second Session request must be rejected while a valid Session exists.

The system must not automatically replace a valid Session just because another execution possesses the Runtime's authentication key.

An expired Session may be replaced through ordinary authenticated recovery.

Explicit replacement requires Owner authorization.

## 9.4 — Session Creation Idempotency

Use a durable authentication operation identifier.

Associate the operation with:

- Runtime UUID.
- Authentication operation UUID.
- Challenge UUID.
- Exact public-key identity.
- Machine identity.
- Resulting Session UUID.
- Resulting fencing token.
- Durable operation outcome.

A retry of the same authenticated operation must recover the same authoritative Session.

A different execution requesting a second Session must be rejected.

Do not store plaintext reusable credentials solely to make response recovery possible.

The selected protocol must explain how the same operation can safely recover its response.

## 9.5 — Session Replacement

Implement explicit Owner-authorized Session replacement.

The process must:

1. Validate Owner authorization.
2. Validate the intended Runtime and replacement operation.
3. Verify the replacement execution and registered key.
4. Lock relevant Runtime, key and Session state.
5. Invalidate the previous Session.
6. Advance the fencing token.
7. Establish the new Session.
8. Record the durable operation outcome.
9. Record the audit event.
10. Commit the state changes and audit event atomically.

The previous Session must lose authority at the committed activation boundary.

A lost replacement response must be recoverable through the same durable operation.

It must not create a second replacement Session.

## 9.6 — Fencing

Use a monotonically increasing per-Runtime fencing token or the approved equivalent.

Every Runtime Session carries its own token.

A stale Session must be rejected when:

- A replacement Session becomes authoritative.
- Its key is revoked.
- Its Machine association is replaced.
- Its Machine becomes unauthorized.
- Its Runtime becomes suspended or retired.
- Its parent Agent becomes suspended or retired.
- Its lease expires.

Pass 4 will reuse the same fencing contract for heartbeat and operational-state updates.

Do not create a separate fencing implementation in Pass 4.

## 9.7 — Lease and Expiration

Use the specification's initial lease:

- Session lease: 60 seconds.
- Intended future heartbeat interval: 15 seconds.
- Four missed heartbeats: diagnostic threshold only.

Pass 3 establishes Session creation, lease expiration and stale-Session rejection.

**Do not implement the Pass 4 heartbeat system or operational-state reporting in this pass.**

Until Pass 4 provides renewal, a Pass 3 Session may expire after its initial lease.

This is intentional.

Do not fabricate Connected, Available or Busy states.

Pass 4 will add authenticated heartbeat and lease renewal without redefining Session authority.

## 9.8 — PostgreSQL Time and Concurrency

PostgreSQL is authoritative for Session expiration.

After acquiring the relevant serialization lock, obtain a fresh database timestamp.

Do not use transaction-start `now()` after a potentially long lock wait.

Use `clock_timestamp()` or an equivalent fresh database-time mechanism.

Do not create time-dependent partial indexes.

Use stable persisted Session state, transactional expiration and unique constraints.

A typical invariant is one persisted active Session per Runtime, with expiration performed transactionally before admitting a replacement.

Test expiration during lock contention.

---

# 10. Runtime Key Rotation and Machine Migration

Use the single authoritative preparation/activation contract in Specification v2.3 Section 8.

Do not implement separate competing workflows for key rotation and Machine migration.

## 10.1 — Preparation

Preparation may include:

- Owner authorization.
- Destination Machine validation.
- Destination MachineCertificate validation.
- Candidate key registration.
- Proof of possession.
- Candidate RuntimeMachineAssociation.
- Durable operation record.
- Explicit migration/rotation intent.

Preparation does not change current operational authority.

The old key, Session and Machine association remain authoritative.

The candidate key and destination association remain non-authoritative.

## 10.2 — Atomic Activation

Activation must produce the required final state in one PostgreSQL transaction.

The transaction must:

1. Revalidate Owner authorization.
2. Lock the Runtime.
3. Lock current key and association state.
4. Validate the candidate key.
5. Validate destination Machine and certificate state.
6. Verify proof of possession.
7. Close the previous Machine association where applicable.
8. Activate the replacement key.
9. Establish the new Machine association where applicable.
10. Invalidate Sessions authenticated under the old key.
11. Advance the fencing token.
12. Revoke the old key.
13. Record the completed operation.
14. Append the application audit event.
15. Commit.

The exact SQL ordering may vary to satisfy immediate PostgreSQL uniqueness constraints.

The final committed state must never contain overlapping old and new operational authority.

Same-Machine key rotation must not unnecessarily change the Machine association.

## 10.3 — Forced Migration

Support explicit Owner-authorized forced migration when the previous Machine is unavailable or compromised.

The operation must:

- Revoke old key authority.
- Invalidate old Sessions.
- Advance fencing.
- Verify the destination Machine.
- Verify destination Machine certificate trust.
- Verify the destination key.
- Establish the new association.
- Preserve historical records.
- Record the forced migration reason.

Lighthouse cannot guarantee that an old physical process stopped.

It guarantees only that Lighthouse rejects obsolete identity, key and Session authority.

## 10.4 — Lost Activation Response

Every migration/rotation operation must have a durable operation identity.

If activation commits but the response is lost:

- Query the durable operation.
- Inspect current authoritative key and Machine association.
- Confirm old Sessions remain invalid.
- Return the original operation outcome.
- Do not blindly repeat activation.

An uncertain PostgreSQL commit must be reconciled before another mutation is attempted.

---

# 11. Lifecycle Integration

Pass 2 owns Agent, Runtime and Machine lifecycle definitions.

Pass 3 extends those transitions to authentication keys, Machine certificates and Sessions.

Do not create a second lifecycle system.

Implement the effects defined by Specification v2.3 Section 12.

At minimum:

| Lifecycle operation | Required Pass 3 effect |
|---|---|
| Agent suspension | Invalidate all child Runtime Sessions; reject new authentication |
| Agent retirement | Invalidate child Sessions and revoke child Runtime keys |
| Runtime suspension | Invalidate its Sessions; prohibit new authentication |
| Runtime retirement | Invalidate Sessions and revoke Runtime authentication keys |
| Machine suspension | Invalidate associated Sessions; reject Machine authentication |
| Machine retirement | Invalidate Sessions, revoke relevant Machine certificate authority and prevent Runtime participation |
| RuntimeMachineAssociation closure | Invalidate Sessions tied to the old association |
| Key revocation | Invalidate Sessions authenticated under that exact key |

Additional requirements:

- Historical keys remain preserved.
- Historical Sessions remain preserved.
- Historical certificates remain preserved.
- Revoked keys never reactivate.
- Revoked certificates never silently reactivate.
- Old Sessions never resume after reactivation.
- Agent reactivation does not automatically reactivate child Runtimes.
- Runtime reactivation requires explicit Owner authorization.
- Machine reactivation requires explicit Owner authorization.
- No lifecycle operation automatically chooses a replacement Machine.
- No lifecycle operation automatically enrolls a new key.

For reversible suspension, retain only those credentials that remain valid under the approved lifecycle policy.

Reactivation must not silently restore previously revoked credentials.

All database changes and attributable audit events must commit atomically.

If a parent lifecycle transition affects multiple child records, it must not partially apply.

---

# 12. Owner API and Administrative UI

Extend the existing Pass 2 Registry UI and Pass 1 Owner authorization.

Do not create another administrative authentication mechanism.

## 12.1 — Owner Administrative Operations

Provide appropriate Owner-authorized operations for:

- Issue enrollment authorization.
- Revoke enrollment authorization.
- View enrollment state.
- Register Machine certificate metadata.
- Activate Machine certificate.
- Revoke Machine certificate.
- View Runtime authentication-key metadata.
- Revoke Runtime key.
- View Runtime Session status.
- Explicitly replace a Runtime Session.
- Prepare Runtime key rotation.
- Activate key rotation.
- Prepare Machine migration.
- Activate Machine migration.
- Reconcile uncertain operations.

All operations must use the existing Owner authentication and fresh-verification mechanisms.

Sensitive changes must use the existing operation-bound OwnerWriteFence and audit architecture.

Do not add broad Owner route prefixes.

Enumerate exact routes and methods.

Owner administration remains on the native Lighthouse desktop/backend path.

It must not be exposed through Caddy's Runtime ingress.

## 12.2 — Enrollment UI

Provide:

- Issue enrollment authorization.
- Select intended Runtime.
- Show intended Machine and association.
- Show expiry.
- Display the one-use credential once.
- Provide a clear copy action.
- Prevent retrieval after the initial display.
- Allow explicit revocation.
- Show consumed, expired and revoked states.

The credential is intentionally exposed to the Owner once for delivery to the intended Runtime.

It must not enter persistent browser storage, logs or ordinary application state.

## 12.3 — Machine Certificate UI

Provide:

- Machine certificate list.
- Fingerprint.
- Serial number.
- Issuer.
- Validity period.
- Current lifecycle state.
- Registration history.
- Revocation state.
- Network-level revocation confirmation where available.

Clearly distinguish:

- Certificate issued.
- Certificate registered.
- Caddy-admitted.
- Application-authorized.
- Revoked.
- Expired.

Do not display private keys or CA signing material.

## 12.4 — Runtime Authentication UI

Provide:

- Enrollment state.
- Current authentication key identity.
- Key algorithm.
- Public-key fingerprint.
- Key lifecycle state.
- Current Session.
- Session expiration.
- Fencing information where appropriate.
- Machine association.
- Machine certificate identity.
- Authentication failures and sanitized reasons.
- Key rotation and migration status.

Do not display private key material.

Do not expose reusable Session secrets.

Do not imply that a valid Session means the Agent is operational or available for work.

## 12.5 — Honest Status Presentation

Pass 3 may show:

- Pending enrollment.
- Enrolled.
- Authentication required.
- Authenticated Session active.
- Session expired.
- Session revoked.
- Key revoked.
- Machine certificate invalid.
- Machine suspended.
- Runtime suspended.
- Retired.

Do not introduce Pass 4 operational statuses:

- Busy.
- Idle.
- Awaiting input.
- Draining.
- Agent-context available.
- Agent-context unavailable.

A valid authenticated Session is not proof of useful Agent activity.

---

# 13. Caddy and Deployment Integration

Extend the existing deployment architecture.

The current Caddy configuration permits only:

- `GET /health/live`
- `GET /health/ready`

Both require Machine mTLS.

Pass 3 may add only the explicitly approved Runtime API routes.

## 13.1 — Exact Route Admission

Update:

- `docker/caddy/Caddyfile`
- `docker/caddy/check_deployment.py`
- `tests/caddy/`
- `docs/development/caddy.md`
- Relevant Compose configuration.
- Backend runtime configuration and API composition.

Use the original request target and exact method/path matching.

Reject:

- HEAD.
- Unexpected methods.
- Queries where not authorized.
- Alternate casing.
- Percent-encoded path variants.
- Duplicate slashes.
- Dot segments.
- Unlisted endpoints.
- Owner API endpoints.
- GitHub/Project/Repo Account endpoints.
- Future Communication Core routes.

Do not broaden access to `/api/*`.

## 13.2 — Header Handling

Caddy must remove all caller-supplied headers before constructing the trusted upstream request.

It may then set:

- Local Host.
- The exact approved Machine certificate fingerprint assertion.
- Only other explicitly required, reviewed transport metadata.

Do not trust arbitrary `X-Forwarded-*` headers.

Uvicorn proxy-header processing must remain disabled unless a separately reviewed contract requires otherwise.

The backend must verify the authenticated Caddy upstream before trusting the Machine fingerprint assertion.

## 13.3 — Upstream TLS

Implement the approved authenticated Caddy-to-backend connection.

The Caddy proxy identity must be distinct from the Machine client identity.

The backend must verify the Caddy identity.

The Caddy configuration must trust the backend server CA.

Caddy must receive no:

- PostgreSQL credentials.
- OpenBao credentials.
- Runtime private keys.
- Machine private keys.
- CA signing private keys.
- Owner authentication secrets.

Preserve the direct native Owner endpoint.

Direct local calls must not gain the ability to impersonate Caddy or a remote Machine.

## 13.4 — Certificate Revocation and Reload

Use the existing Caddy validation/reload procedure.

Preserve:

- Private LAN ingress.
- Explicit LAN binding.
- No public Internet exposure.
- No automatic ACME.
- No router forwarding.
- No VPN.
- No new externally published backend port.

A failed Caddy reload must never restore application-level Runtime authority.

Document the difference between certificate allowlist updates and database authority revocation.

Update deployment preflight tests to reject configurations that widen access beyond the exact Runtime route set.

---

# 14. PostgreSQL Persistence

Use the existing architecture:

- PostgreSQL 17.
- `lighthousedb`.
- `public`.
- SQLAlchemy 2.x.
- Psycopg 3.
- Alembic.

No SQLite fallback.

No Redis.

No new persistence service.

No generic Unit of Work.

## 14.1 — Expected Persistence Responsibilities

The pass is expected to require persistence for:

- RuntimeAuthenticationKey.
- MachineCertificate.
- EnrollmentAuthorization.
- Runtime authentication challenges.
- Durable authentication operations.
- RuntimeSession.
- Session replacement operations.
- Runtime key rotation operations.
- Runtime migration operations.
- Associated revocation and lifecycle history.

Exact table boundaries must follow cohesive responsibilities.

Do not create placeholder tables for Pass 4 or Pass 5.

## 14.2 — UUID Identity

All persistent domain records use:

- UUID primary keys named `uid`.
- Python `uuid.UUID`.
- PostgreSQL native UUID.
- Application-generated UUIDs.
- Immutable identity semantics.
- `<entity>_uid` foreign-key naming.

No composite primary keys.

No auto-incrementing integer primary keys.

## 14.3 — Integrity Constraints

PostgreSQL must enforce:

- One active authentication key per Runtime under the approved key lifecycle.
- One active Session per Runtime.
- Enrollment authorization single consumption.
- Unique Machine certificate fingerprint.
- Durable authentication operation identity.
- Unique operation identifiers for migration/rotation.
- Correct foreign-key relationships.
- Historical key and Session preservation.
- Appropriate certificate and key lifecycle constraints.

Use stable persisted states for uniqueness.

Do not use time-dependent partial-index predicates.

Expire or invalidate prior active rows transactionally before admitting replacements.

## 14.4 — Transaction Ownership

Services determine atomic operations.

Infrastructure supplies the existing SQLAlchemy mechanics.

The following must be atomic:

- Enrollment token consumption and candidate-key registration.
- Proof-of-possession activation.
- Session creation.
- Session replacement.
- Fencing-token advancement.
- Key revocation.
- Machine certificate application revocation.
- Migration activation.
- Key rotation activation.
- Lifecycle effects.
- Application audit event creation.

Audit append must occur before commit.

If audit persistence fails, the authority change must roll back.

No database transaction may remain open during:

- Cryptographic hardware operations.
- External network requests.
- Caddy reloads.
- Manual certificate operations.
- External credential-provider operations.

Account for SQLAlchemy autobegin behavior.

Use the existing TransactionManager and explicit dependency injection.

## 14.5 — Concurrency and Fresh Time

Use actual PostgreSQL 17 integration tests.

Acquire serialization locks before reading mutable authority.

Obtain fresh PostgreSQL time after lock acquisition.

Validate:

- Session lease.
- Challenge expiry.
- Enrollment expiry.
- Key lifecycle.
- Certificate lifecycle.
- Current RuntimeMachineAssociation.
- Current Runtime and Machine lifecycle.

A request waiting on a lock must not use an earlier transaction-start timestamp to renew or authenticate an expired Session.

---

# 15. Restoration and Authority Reconciliation

Extend Pass 1's external Owner control and recovery architecture.

Do not create a second independent recovery system.

The existing private elevated operator and recovery-code arrangement remain authoritative.

## 15.1 — Fail-Closed Startup

After an authorized database restoration, the backend must reject Runtime participation from its first request.

This includes:

- Runtime authentication.
- Enrollment completion.
- Session recovery.
- Session renewal when Pass 4 exists.
- Key activation.
- Migration activation.
- Machine identity participation.
- Runtime operations.

The recovery gate must be established before privileged APIs become available.

## 15.2 — Stale Credential Rejection

Using disposable PostgreSQL, control records and test-owned credentials:

1. Create a backup containing previously valid Runtime keys, Sessions and enrollment authorizations.
2. Revoke a Runtime key after the backup.
3. Invalidate a Runtime Session after the backup.
4. Consume or revoke an enrollment authorization after the backup.
5. Revoke a Machine certificate after the backup.
6. Restore the historical database.
7. Start Lighthouse with reconciliation incomplete.
8. Attempt Runtime authentication with the obsolete key.
9. Attempt Session recovery with the obsolete Session.
10. Attempt enrollment with the consumed authorization.
11. Attempt Machine authentication using the revoked certificate.
12. Verify all attempts are rejected.
13. Restart Lighthouse during recovery.
14. Repeat the attempts.
15. Complete reconciliation.
16. Repeat the attempts again.

No obsolete credential may regain authority.

## 15.3 — Revocation Reconciliation

Preserve or reconstruct current revocation information independently of the restored historical PostgreSQL state.

Reconcile:

- Runtime authentication keys.
- Enrollment authorizations.
- Runtime Sessions.
- Machine certificates.
- Machine lifecycle.
- RuntimeMachineAssociations.
- Agent lifecycle.
- Owner recovery state.
- Caddy's current allowed-client certificate directory.

Do not restore an old Caddy allowlist alongside historical database snapshots without an explicit security review.

Do not automatically reactivate certificates or keys because their historical database records appear active.

If current trust cannot be established, remain recovery-required.

## 15.4 — Owner-Controlled Reactivation

Following restoration:

- Owner recovery must be completed through the existing Pass 1 mechanism.
- A newly verified Owner authenticator is required.
- Runtime Sessions remain invalid.
- Pending enrollment credentials remain invalid.
- Revoked keys remain revoked.
- Runtime credentials must be explicitly re-established or reauthorized.
- Machine certificate trust must be reconciled.
- Runtime participation requires explicit Owner authorization.

Preserve historical records.

Do not silently restore authority.

---

# 16. Explicitly Out of Scope

Pass 3 must not implement:

## Pass 4 — Runtime Integration and Presence

- Production Codex App Server adapter.
- Production Dot adapter.
- Agent execution-context integration.
- Connector process management.
- Heartbeat scheduling.
- Lease renewal/heartbeat endpoints.
- Operational-state reporting.
- Capability manifests.
- Capability verification.
- Runtime progress tracking.
- Busy/Idle/Draining states.
- Agent-context availability monitoring.

A small protocol test client or signing harness is permitted where necessary to demonstrate Pass 3 authentication.

It must not become a production Agent Connector or execute Agent work.

## Pass 5 — ProjectRole Authorization

- ProjectRole persistence changes.
- RoleAssignment.
- WorkAssignment.
- Project permission enforcement for Runtime actions.
- Automatic Runtime allocation.
- Role reassignment.
- Messaging.
- Delivery and acknowledgement.

## General Exclusions

- New Owner authentication mechanism.
- Multiple human accounts.
- Separate Windows accounts.
- Separate Windows logon sessions.
- Mandatory isolated Agent workers.
- A new PKI signing service.
- CA private-key storage in Lighthouse.
- Redis.
- New persistence infrastructure.
- Generic Unit of Work.
- Generic authorization framework.
- Agent orchestration.
- Model provider selection.
- Automatic Machine discovery.
- Automatic Agent enrollment.
- Automatic Runtime migration.

Do not create placeholders for deferred functionality.

---

# 17. Testing and Acceptance

Testing must demonstrate the actual security and concurrency guarantees.

Use:

- Actual PostgreSQL 17.
- Existing transaction fixtures.
- Existing Owner authentication tests.
- Existing audit failure injection.
- Existing Caddy deployment checks.
- Disposable test PKI.
- Test-owned Runtime keys.
- Actual Windows signing verification.
- Existing Python 3.15/Linux environment.
- Existing Rust/Tauri test infrastructure where appropriate.

## 17.1 — Enrollment

Verify:

- One-use token.
- Fifteen-minute expiry.
- Hash-only storage.
- Correct Runtime binding.
- Correct Machine association binding.
- Wrong Machine rejection.
- Wrong Runtime rejection.
- Concurrent token consumption.
- Replay prevention.
- Proof of possession.
- Lost-response recovery.
- Credential revocation.
- No secret leakage.

## 17.2 — Runtime Cryptographic Identity

Verify:

- Independent keys per Runtime.
- Correct algorithm enforcement.
- Public-key validation.
- Signature verification.
- Invalid signature rejection.
- Challenge replay rejection.
- Wrong audience rejection.
- Wrong request target rejection.
- Request-body integrity.
- Key revocation.
- Historical key preservation.
- No private-key persistence in PostgreSQL.

## 17.3 — Actual Windows Signing

Use a disposable test-owned Runtime key on KEVEN.

Verify the selected CNG/platform implementation performs actual signing.

Verify:

- Key creation.
- Key protection.
- Signing.
- Public-key registration.
- Backend signature verification.
- Key deletion/revocation.
- No private material in logs.

Do not create additional Windows accounts or logon sessions.

Do not use Craig's production Runtime credentials.

## 17.4 — Machine Trust

Verify:

- Valid Machine certificate.
- Correct CA.
- Correct certificate chain.
- ClientAuth EKU.
- Certificate expiration.
- Not-yet-valid certificate.
- Wrong CA.
- Revoked certificate.
- Certificate fingerprint mapping.
- Unknown fingerprint.
- Machine suspension.
- Machine retirement.
- Multiple Runtimes on one Machine.
- One active Machine association per Runtime.

## 17.5 — Proxy Trust

Using an isolated test Caddy/backend environment, verify:

- Actual Machine mTLS.
- Actual Caddy-to-backend authentication.
- Valid proxy client certificate.
- Wrong proxy CA.
- Wrong proxy certificate.
- Missing proxy certificate.
- Forged caller identity headers.
- Direct-loopback Machine identity forgery.
- Direct backend request to Runtime endpoint.
- Caller-supplied forwarding headers.
- Wrong backend certificate.
- Caddy TLS verification.
- Exact method/path admission.
- No broad API access.
- Existing health routes remain functional.

Verify that the backend does not trust the Machine fingerprint unless the authenticated Caddy boundary has been established.

## 17.6 — Certificate Revocation

Verify:

- Database revocation immediately denies Runtime authority.
- Existing Sessions lose authority.
- New authentication fails.
- Existing TLS connections cannot continue authorized operations.
- Removing the leaf from Caddy prevents subsequent connections after successful reload.
- Failed Caddy reload does not restore application participation.
- A valid unrelated Machine remains usable.
- Revocation state is accurately represented.

Do not claim that an established TLS connection was physically terminated merely because the certificate was removed from the allowlist.

## 17.7 — Runtime Sessions

Verify:

- Session creation.
- One active Session per Runtime.
- Unsolicited second Session rejection.
- Expired Session recovery.
- Explicit Owner replacement.
- Fencing-token advancement.
- Stale Session rejection.
- Exact authentication key identity.
- Exact Machine association identity.
- Session expiry.
- Lost Session creation response.
- Lost replacement response.
- Durable operation recovery.
- Session history preservation.

## 17.8 — PostgreSQL Concurrency

Using actual PostgreSQL 17, verify:

- Concurrent enrollment.
- Concurrent enrollment token consumption.
- Concurrent Session creation.
- Concurrent Session replacement.
- Competing key activation.
- Concurrent key revocation and authentication.
- Concurrent Machine certificate revocation and Session authentication.
- Concurrent Machine migration and authentication.
- Concurrent lifecycle changes.
- Expiration during lock contention.
- Fresh database-time evaluation.
- Unique active Session enforcement.
- Unique active key enforcement.
- No overlapping migration authority.
- Atomic audit and state transitions.

## 17.9 — Key Rotation and Migration

Verify:

- Candidate preparation grants no authority.
- Candidate proof of possession.
- Same-Machine rotation.
- Cross-Machine migration.
- Old Session invalidation.
- Old key revocation.
- Fencing advancement.
- Association history preservation.
- Destination verification.
- Forced migration.
- Lost activation response.
- Crash before commit.
- Crash after commit.
- Audit append failure.
- No blind operation replay.

## 17.10 — Lifecycle Integration

Verify:

- Agent suspension.
- Agent retirement.
- Runtime suspension.
- Runtime retirement.
- Machine suspension.
- Machine retirement.
- Association closure.
- Session invalidation.
- Key revocation where required.
- Reactivation.
- No automatic credential restoration.
- No automatic Runtime enrollment.
- Historical records remain intact.

## 17.11 — Restoration

Verify the complete stale Runtime credential scenario in Section 15.

Specifically verify rejection:

- On the first request after backend startup.
- Before reconciliation.
- After restart during recovery.
- After reconciliation.

A recovery process that becomes secure only after background cleanup is unacceptable.

## 17.12 — Audit and Secret Hygiene

Verify:

- Enrollment issuance and consumption are audited.
- Key registration and revocation are audited.
- Session creation and replacement are audited.
- Machine certificate changes are audited.
- Migration and rotation are audited.
- Successful changes and audit events commit together.
- Audit failure rolls back authority changes.
- Failed attempts use the bounded failure-audit path.
- No private key, enrollment token, Session secret or certificate private material appears in logs or API responses.

## 17.13 — Existing Application Regression

Verify all Pass 1 and Pass 2 functionality remains intact:

- Owner authentication.
- Owner bootstrap/recovery gate.
- Owner audit.
- Project administration.
- Repo Account administration.
- GitHub authorization.
- Agent Registry.
- Machine management.
- Runtime management.
- Historical associations.
- Backend HTTPS.
- Caddy health-only behavior.
- Existing protected credential handling.

Do not claim that Pass 3 resolves previously documented unexecuted Pass 1 deployment or full physical restoration acceptance checks.

Carry forward the actual verification evidence and limitations.

---

# 18. Documentation

Update the relevant documentation as part of the same pass.

Expected areas:

- Runtime authentication protocol.
- Runtime key custody.
- Enrollment workflow.
- Runtime Session lifecycle.
- Session fencing.
- Machine certificate lifecycle.
- Caddy identity propagation.
- Caddy-to-backend trust.
- Runtime API route contract.
- Key rotation.
- Machine migration.
- Revocation.
- Restoration reconciliation.
- PostgreSQL schema and constraints.
- Owner Registry UI.
- Windows and Linux verification evidence.

Update:

- `docs/development/caddy.md`
- `docs/development/openbao.md` only if an actual credential/recovery integration change is necessary.
- `docs/development/owner-operator-runbook.md` where restoration behavior changes.
- Relevant Registry implementation documentation.
- `docs/development/agent-registry-roadmap.md`.
- Backend/frontend local AI contracts where new durable conventions require it.
- Caddy deployment preflight and test documentation.

Specification v2.3 remains authoritative.

Do not casually modify the architecture specification to accommodate implementation convenience.

If a real architectural amendment is required, present it to Craig before changing the baseline.

---

# 19. Pull Request and Deliverables

Once the approved design has been implemented and independently reviewed, produce one coherent Pass 3 feature branch and PR targeting `development`.

The PR must contain:

1. Approved Pass 3 technical design document.
2. Runtime enrollment implementation.
3. Runtime authentication-key domain and persistence.
4. MachineCertificate domain and persistence.
5. Runtime authentication challenge/operation implementation.
6. RuntimeSession implementation.
7. Session fencing.
8. Session replacement and idempotency.
9. Key rotation and Machine migration.
10. Lifecycle integration.
11. Trusted Caddy identity propagation.
12. Authenticated Caddy-to-backend connection.
13. Exact Runtime API route admission.
14. Owner Registry UI extensions.
15. PostgreSQL migrations and constraints.
16. Application audit integration.
17. Windows signing verification.
18. Actual PostgreSQL concurrency evidence.
19. Caddy mTLS and proxy-trust evidence.
20. Restoration security tests.
21. Documentation updates.
22. Exact final commit SHA.
23. Explicit list of acceptance checks not executed.

Push the feature branch and open the PR when the implementation and independent review are ready.

Do not merge.

# 20. Operational Authorization Boundaries

The approved implementation phase authorizes code changes and disposable test activity.

It does NOT authorize:

- Issuing production Machine certificates.
- Exporting or modifying existing CA signing keys.
- Registering actual KEVEN production Machine credentials.
- Registering production Runtime keys.
- Enrolling Codex or Dot into Lighthouse.
- Changing the live Caddy allowed-client directory.
- Performing live certificate revocation.
- Reloading or restarting production Caddy for certificate changes.
- Modifying live PKI.
- Changing OpenBao production credentials.
- Live database reset or restoration.
- Production deployment cutover.
- Enabling Runtime ingress for actual Agents.
- Any operation that changes actual Runtime or Machine authority.

Use:

- Disposable PostgreSQL databases.
- Test-owned Runtime keys.
- Disposable certificate authorities.
- Disposable Machine certificates.
- Isolated Caddy configuration.
- Test-owned protected control records.

The actual Machine certificate provisioning and Runtime enrollment process must be presented to Craig for separate approval before execution.

No production Agent Runtime is enrolled merely because the code has been merged.

# 21. Roles and Review

## Dot — Implementation Owner

Dot owns implementation.

Responsibilities:

- Implement the approved protocol and design.
- Maintain cohesive domain boundaries.
- Implement application services and repositories.
- Implement cryptographic verification and key lifecycle.
- Implement enrollment.
- Implement Runtime Sessions.
- Implement Machine certificate mapping.
- Implement Caddy integration.
- Implement migration and key rotation.
- Implement tests.
- Maintain documentation.
- Produce the PR and verification evidence.

## Codex — Lead Engineer and Independent Reviewer

Codex owns technical leadership and independent verification.

Responsibilities:

- Prepare the Stage 1 technical design brief.
- Compare and select the approved Runtime authentication protocol.
- Review the key custody design.
- Review the Caddy-to-backend trust boundary.
- Review the Runtime API route contract.
- Review enrollment and replay protection.
- Review Session idempotency and fencing.
- Review PostgreSQL concurrency.
- Review key rotation and migration.
- Review lifecycle integration.
- Review restoration reconciliation.
- Independently inspect the actual final PR head.
- Identify any divergence from Specification v2.3.

Codex must review the implementation itself, not merely the tests or PR description.

Codex must not independently approve its own implementation.

If Codex implements a bounded component, Dot or another independent reviewer must review that work.

## Craig — Project Owner

Craig retains:

- Architectural authority.
- Technical design approval.
- Scope approval.
- Live operational authorization.
- Final acceptance.
- Merge authority.

# 22. Completion Criteria

Pass 3 is complete only when:

1. The Runtime authentication protocol has been approved and implemented.
2. Enrollment works end to end.
3. Runtime keys are independently registered and verifiable.
4. Actual Windows signing works through the selected protected key mechanism.
5. Machine certificates are mapped to registered Machine identities.
6. Caddy authenticates Machines and forwards trusted identity through an authenticated upstream boundary.
7. Direct loopback requests cannot forge Machine identity.
8. Runtime authentication establishes valid Sessions.
9. Unsolicited second Sessions are rejected.
10. Lost authentication responses are safely recoverable.
11. Fencing rejects obsolete Sessions.
12. Key rotation and Machine migration are atomic and recoverable.
13. Agent, Runtime and Machine lifecycle changes invalidate authority appropriately.
14. Restoration cannot revive stale Runtime credentials.
15. Application audit records commit with successful authority changes.
16. PostgreSQL constraints and concurrency guarantees are demonstrated.
17. The Owner Registry UI exposes the new administrative capabilities.
18. Existing Pass 1 and Pass 2 workflows remain functional.
19. Codex independently approves the exact final implementation head.
20. Craig accepts and merges the PR.

Do not mark Pass 3 complete merely because the authentication endpoint accepts a valid signature.

The Machine trust boundary, Runtime identity, Session lifecycle, fencing, recovery and concurrency guarantees must all be demonstrated.

After Pass 3 is accepted and merged, stop.

Do not begin Pass 4 without explicit authorization.

---

# Final Instruction

Pass 3 transforms the Lighthouse Agent Registry from a collection of registered identities into a cryptographically authenticated identity and trust system.

Preserve the separation between Owner, Machine, Runtime and Session authority.

Use established cryptographic standards.

Keep private keys on their respective Machines.

Never trust caller-supplied Machine identity.

Never allow a stale Session or revoked key to regain authority.

Do not permit overlapping Runtime authority during migration or key rotation.

Preserve historical identity and audit information.

Do not allow restoration to resurrect revoked credentials.

Keep the existing trusted local Windows workflow intact.

Do not prematurely implement Agent Connectors, presence, heartbeat, capability manifests, ProjectRole assignments or messaging.

**Codex establishes and reviews the security design. Dot implements the approved design. Codex independently reviews the implementation. Craig retains final authority.**
