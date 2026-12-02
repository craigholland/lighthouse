# Codex / Dot Implementation Handoff
# Lighthouse — Agent Registry Pass 1
## Owner Authentication, Audit & Recovery Foundation

**Project:** Lighthouse
**Repository:** https://github.com/craigholland/lighthouse
**Target Branch:** `development`
**Pass:** 1 of 5
**Implementation Owner:** Dot — Implementation Engineer
**Lead Engineer / Independent Reviewer:** Codex
**Project Owner / Merge Authority:** Craig
**Authorization:** Pass 1 implementation authorized; live operational changes require separate approval.

---

# 1. Mission

Implement Pass 1 of the Lighthouse Agent Registry initiative.

Pass 1 establishes the Owner authentication, administrative authorization, application audit and restoration-recovery foundation required by all subsequent Agent Registry functionality.

This is a foundational security increment. It must protect existing Lighthouse administration as well as establish the mechanisms that future Agent Registry services will use.

The intended result is a functional Lighthouse application in which:

- The single human Owner can authenticate independently.
- Administrative functionality requires authenticated Owner authority.
- Owner authentication is handled through the native desktop application.
- Owner credentials are not exposed to the React WebView.
- Initial Owner bootstrap is explicitly controlled.
- Lost-authenticator recovery is supported through independently held recovery authority.
- Restoration cannot silently resurrect previously revoked authority.
- Administrative state changes have attributable application audit records.
- Existing Project, Repo Account and GitHub workflows continue functioning under the new Owner authentication boundary.
- Existing PostgreSQL data and GitHub identities are preserved.

This pass must establish these capabilities without prematurely implementing the Agent Registry itself.

**Pass 1 is an Owner security and administration foundation, not an Agent Runtime implementation.**

# 2. Authoritative Documents and Standards

Before modifying anything, read and understand the following:

1. `docs/architecture/agent-registry-identity.md` — Specification v2.3.
2. The current repository copy of **Pass 1 Technical Design and Security Decision Brief**.
3. `docs/development/agent-registry-roadmap.md`.
4. Root `AGENTS.md`.
5. `docs/architecture/standards/README.md`.
6. `docs/architecture/lighthouse-bindings.md`.
7. `src/backend/__ai__.md`.
8. `src/frontend/__ai__.md`.
9. `docker/__ai__.md`.
10. `docs/development/__ai__.md`.
11. Existing OpenBao backup and restoration documentation.

The current specification is the architectural authority.

The Pass 1 Technical Design Brief resolves implementation details that the specification deliberately delegates.

The roadmap establishes implementation sequencing and scope.

Existing Craig Architecture standards and Lighthouse bindings remain authoritative for engineering conventions.

Do not consult `_archive/` for current architectural guidance.

Do not use superseded Windows account isolation proposals as implementation requirements.

If any active document conflicts with another, identify the conflict before implementation rather than silently selecting whichever interpretation is convenient.

# 3. Owner-Approved Decisions

The following decisions have been explicitly approved by Craig and are not open for reconsideration during this pass.

## 3.1 — Trusted Local Agent Workflow

Codex, Dot and Lighthouse continue operating under Craig's existing Windows account and desktop environment.

The following are NOT required:

- Separate Windows accounts.
- Separate Windows logon sessions.
- Separate Windows desktops.
- User switching.
- Mandatory isolated workers.
- VMs for Agent isolation.
- A separate Windows service for the Owner broker.

Preserve existing:

- Codex application access.
- Dot application access.
- Browser/computer tools.
- GitHub App identities.
- Repository checkouts.
- Development tools.
- Authorized local maintenance workflows.

Codex and Dot are trusted local Agents.

This is an explicit deployment trust decision, not a claim that Lighthouse can contain a hostile process running with Craig's existing Windows privileges.

Do not introduce acceptance tests that require same-account Agent processes to be unable to read every file or inspect every process accessible to that Windows account.

The actual security requirements are:

- Agent Runtime credentials do not establish Owner authority.
- An Agent's claimed Owner UUID does not establish Owner authority.
- Localhost access does not establish Owner authority.
- Machine identity does not establish Owner authority.
- Owner-only operations require authenticated Owner authorization.
- The Lighthouse native interface must not unnecessarily expose Owner credentials to its WebView.

## 3.2 — Owner Authentication Scope

Owner authentication applies to ALL Lighthouse administrative functionality.

This includes existing:

- Project administration.
- Repo Account administration.
- GitHub administration.
- Credential diagnostics.
- Workspace administration reads.
- Future Agent Registry administration.

Do not implement Owner authentication only on newly introduced Registry endpoints.

## 3.3 — Elevated Operator and Recovery Authority

Craig has approved the proposed operational arrangement:

- A private elevated operator handles bootstrap, authenticator/recovery changes and restoration.
- The operator uses a protected external control record.
- A separate 256-bit offline recovery code is maintained on paper.
- Two paper copies are kept in separate secured locations.
- Recovery codes are rotated after confirmed recovery or rotation.
- Normal Lighthouse administration remains unelevated.
- Database restoration requires the protected recovery procedure and a newly verified Owner authenticator.

The recovery code is independent of OpenBao's root token, recovery password and Shamir shares.

## 3.4 — Engineering Authority

- Dot is the default implementation owner.
- Codex is Lead Engineer and independent reviewer.
- Codex owns security review, transaction analysis and verification.
- Craig retains final acceptance and merge authority.
- No implementation pass automatically authorizes live operational changes.

# 4. Repository Baseline and Branching

The previously verified development baseline is:

`9e69ea208e9db821aa05ff8169b46c3781f8eb77`

Verified source tree:

`4841a8886decb8c6f2dcb1f048d77498beac4e4b`

Before beginning:

1. Fetch the current repository state.
2. Verify the current `development` branch head.
3. Confirm whether the baseline has advanced.
4. Inspect any changes since the investigated baseline.
5. Verify the working tree is clean.
6. Establish a new Pass 1 feature branch from the verified current `development` head.

Do not implement against an outdated checkout.

Do not reset or overwrite existing work.

Do not modify `main` or commit directly to `development`.

The implementation should be delivered as one coherent feature branch and PR targeting `development`, unless a meaningful integration boundary justifies a separately approved split.

Use the existing GitHub workflow and local engineering conventions.

# 5. Preliminary Technical Validation

Before substantial implementation, conduct a bounded technical preflight.

The Pass 1 brief proposes Windows Hello/WebAuthn, native Tauri credential handling, a protected elevated operator, an external restoration-control record and backend HTTPS.

Validate these proposals against the actual repository, Windows environment and Python/Linux dependency combination.

In particular:

- Confirm the actual packaged Tauri origin and WebAuthn RP ID compatibility.
- Confirm Windows WebAuthn API integration.
- Confirm the existing Cargo dependency versions and required features.
- Confirm Python 3.15 compatibility of the selected WebAuthn verification library.
- Verify the Linux dependency closure.
- Confirm the backend TLS and Caddy health-upstream design is compatible with existing deployment architecture.
- Confirm that Windows/WSL can observe atomic replacement of the protected control directory.
- Verify the intended Windows ACL behavior using actual test identities and privileges.

The brief's technical choices are the selected design direction.

If a material security or platform incompatibility is discovered, produce a concise technical decision report for Craig before changing the approved security boundary.

Do not silently substitute a different authentication protocol, recovery model, trust boundary or deployment requirement.

Ordinary engineering choices within the approved design remain Codex's responsibility.

# 6. Pass 1 Implementation Scope

The implementation consists of the following cohesive areas.

## 6.1 — Owner Domain and Application Contracts

Introduce the domain concepts required for single-owner administration.

Expected concepts include:

- Owner identity.
- Owner authenticator.
- Owner Session.
- WebAuthn ceremony/challenge.
- Owner security operation.
- Owner recovery state.
- Application AuditEvent.
- Installation security state.

Use native Python domain values consistent with Craig Architecture standards.

Requirements:

- UUID primary identities named `uid`.
- Frozen/slotted dataclasses where appropriate.
- Immutable domain values.
- Explicit lifecycle/state representations.
- No SQLAlchemy dependencies in domain objects.
- No Pydantic dependencies in domain objects.
- No HTTP dependencies in domain objects.
- No operating-system APIs in domain objects.
- No cryptographic implementation details in domain objects.

Preserve the single-Owner model.

Enforce the singleton Owner invariant through appropriate persistence constraints.

Do not introduce:

- Multi-user authentication.
- Organizations.
- Tenants.
- Roles for multiple human administrators.
- Generic identity-provider abstractions without a concrete requirement.
- A speculative general-purpose secrets API.

Owner identity is distinct from GitHub account identity and Repo Account identity.

A GitHub repository owner must never be promoted into the Lighthouse Owner identity.

## 6.2 — Owner Authentication Through Windows Hello

Implement Windows Hello platform authentication through the existing Tauri native architecture.

Use Microsoft's native WebAuthn registration and assertion APIs.

The intended trust boundary is:

```text
Human Owner
    |
    v
Windows Hello
    |
    v
Tauri Rust Owner Broker
    |
    | Verified HTTPS
    v
Lighthouse Backend
    |
    v
Owner Authentication Services
    |
    v
PostgreSQL
```

The React WebView receives only:

- Authentication status.
- Locked/unlocked state.
- Public Owner information.
- Sanitized errors.
- Explicitly approved administrative results.

It must never receive:

- Owner Session bearer secrets.
- Private signing keys.
- WebAuthn private material.
- Recovery codes.
- Bootstrap capabilities.
- Raw authentication challenges beyond what is required for the approved browser/native flow.

### WebAuthn profile

Use the Pass 1 brief's proposed initial profile:

- Windows platform authenticator.
- User presence required.
- User verification required.
- ES256 / COSE algorithm `-7`.
- Attestation `none`.
- Reject backed-up or multi-device credentials for this initial platform-credential profile.
- No claim of TPM attestation.
- Signature counters are supplementary checks, not proof of physical clone prevention.

The backend verifies:

- Exact challenge.
- Exact origin.
- RP ID hash.
- Signature.
- Registered active credential.
- Approved algorithm.
- Required user verification.

Use the maintained `webauthn` Python library, proposed version `3.0.1`, after verifying compatibility with the existing Python 3.15 environment.

Do not implement a custom WebAuthn or cryptographic verifier.

### Packaged Tauri origin

The proposed packaged origin is:

`https://tauri.localhost`

Proposed RP ID:

`tauri.localhost`

Enable the appropriate Tauri HTTPS scheme configuration.

Verify the actual packaged window URL before privileged native commands.

Only the main packaged Lighthouse window may invoke Owner authentication commands.

Do not permit arbitrary WebViews or remotely loaded pages to invoke the native authentication broker.

The native client must control the backend URL, origin and challenge inputs.

JavaScript must not be able to supply an alternative RP ID, origin, challenge or backend destination.

### Native dependencies

Inspect the current locks.

The brief identifies:

- Existing Windows crate version `0.62.2`.
- Existing `reqwest` version `0.13.5`.
- Python `webauthn==3.0.1`.

Promote required dependencies to explicit, narrowly featured dependencies where appropriate.

Update existing Cargo and Python locks.

Do not introduce another package manager.

Do not perform speculative dependency upgrades unrelated to Pass 1.

## 6.3 — Owner Session Management

Implement a dedicated Owner Session mechanism.

### Session rules

- One active Owner Session.
- Successful login atomically replaces the previous Session.
- Generate a server-side 256-bit opaque bearer secret.
- Transmit only over verified HTTPS.
- Store a SHA256 verifier and independent Session UUID in PostgreSQL.
- Keep the raw secret only in Tauri Rust process memory.
- Redact authentication diagnostics.
- Perform best-effort buffer clearing.

Never place the raw Session secret in:

- React state.
- Web Storage.
- Cookies.
- Frontend caches.
- Environment variables.
- Command-line arguments.
- Persistent Session files.
- Logs.
- Ordinary application configuration.

### Initial Session lifetime

| Parameter | Initial value |
|---|---:|
| Absolute lifetime | 8 hours |
| Idle lifetime | 15 minutes |
| WebAuthn challenge expiry | 2 minutes |

Evaluate expiry using fresh PostgreSQL database time.

Do not automatically extend the absolute lifetime.

### Keep-alive

Only explicit native keep-alive POST requests may update idle activity.

The UI may issue these while the Owner is unlocked and has recent user activity.

Metadata GET requests must remain read-only.

Rendering, polling or navigating must not silently keep an Owner Session alive indefinitely.

### Logout and application lifecycle

On:

- Logout.
- Application exit.
- Windows lock.
- Windows logoff.
- System suspend.

The native client discards its raw Session secret and attempts server-side revocation.

If the server cannot acknowledge revocation, the client must not claim that revocation succeeded.

The expiration policy remains the fallback bound.

Unlocking or restarting the application requires a new Windows Hello authentication.

### Lost login response

If login commits but the response is lost:

- Do not persist plaintext Session secrets for recovery.
- Do not automatically replay authentication mutations.
- Require a fresh explicit Windows Hello login.
- The new successful login may replace the unreachable previous Session.

Clear native authentication state on rejection.

Require a new explicit user action.

## 6.4 — Fresh User Verification Grants

Introduce one-use, operation-bound fresh verification grants.

These are required for:

- Authenticator changes.
- Recovery-code changes.
- Revocation of all Owner Sessions.
- GitHub grant initiation.
- Repo Account Save/reconnect.
- Project Save.
- Later destructive administration.

Each grant must be bound to:

- Owner Session.
- Operation UUID.
- Exact HTTP method.
- Exact request path.
- SHA256 of the exact bounded request body bytes.
- Two-minute expiry.

The native broker retains and sends the same request-body bytes.

Do not invent a custom canonical-JSON signing scheme.

A native confirmation must show the consequential target before requesting fresh Windows Hello verification.

The verification grant must be atomically claimed.

Repeated claims must return an appropriate held/uncertain outcome rather than silently rerunning an external effect.

For external operations:

1. Validate Owner authority.
2. Validate fresh verification.
3. Atomically claim the grant and record admission.
4. Perform the external operation without an open database transaction.
5. Record the actual outcome separately.

An admission event does not establish provider success.

For final local mutations:

1. Revalidate Owner authority.
2. Revalidate the exact operation and grant.
3. Apply the state change.
4. Write the successful audit event.
5. Commit together.

## 6.5 — Protected Operator and External Control Record

Implement the private elevated operator and external control-state mechanism.

The control record must live outside PostgreSQL and OpenBao snapshot rollback.

### Control record contents

Include:

- Version.
- Installation UUID.
- Permanent Owner UUID.
- Current authority epoch.
- Initialized flag.
- Recovery-code UUID.
- Recovery-code verifier.
- Expected database instance identity.
- Current operating mode.
- Pending security-operation UUID and epoch where applicable.

Never store:

- Plaintext recovery code.
- Raw Owner Session secret.
- Private signing keys.
- Other reusable authentication secrets.

### Windows security

Only the elevated private operator may write the control record.

The regular native broker and backend receive read-only access.

Use an appropriately protected host directory:

- Owned by SYSTEM or Administrators.
- Protected ACLs.
- No ordinary Owner/Agent WRITE_DAC.
- No ordinary Owner/Agent WRITE_OWNER.
- No ordinary Owner/Agent write permission.
- No inherited Creator Owner shortcut.
- No ordinary Owner SID as object owner.

The directory must be mounted read-only into the backend.

Mount the directory rather than relying on a single bound inode so atomic replacement remains visible.

Use:

- Exclusive operation ownership.
- Atomic file replacement.
- Flushed writes.
- Strict schema/version validation.
- Explicit error handling.

Missing, malformed, unsupported or mismatched control state must fail closed.

Do not initialize permissive defaults.

Test Windows/WSL visibility and durability.

### Private operator

The elevated operator must be a narrowly scoped administrative program.

It is not a general command executor.

It must not provide arbitrary:

- Shell commands.
- Filesystem access.
- SQL execution.
- HTTP proxying.
- Environment modification.
- General-purpose IPC.

It must not accept recovery secrets through:

- Command-line arguments.
- Environment files.
- Captured logs.
- Ordinary application IPC.

Normal Lighthouse operation must not require elevation.

The private operator is used only for explicitly authorized setup, authenticator/recovery transitions and restoration.

## 6.6 — Backend Restoration and Admission Gate

The backend must verify the external control record and matching PostgreSQL security state before accepting privileged operations.

Required matching information includes:

- Installation UUID.
- Owner UUID.
- Authority epoch.
- Control mode.
- Expected database identity.

Use PostgreSQL's cluster `system_identifier` and current database OID as additional replacement/rollback detectors.

These values are not authentication credentials.

Grant only the necessary PostgreSQL function EXECUTE permission if required by the runtime database role.

Do not grant general monitoring or administrative privileges.

### Admission behavior

The backend must:

- Revalidate the control gate on privileged requests.
- Reject privileged operations unless control state is `ready` and database state matches.
- Fail closed on missing or mismatched state.
- Prevent recovery-required state from being cleared by restoring an older database marker.

Preserve the existing health semantics:

- `/health/live` remains process-only.
- `/health/ready` retains database/schema readiness.
- A separate minimal recovery-status response exposes only sanitized locked/setup/recovery-required state.

Privileged operations return a sanitized recovery-required error while blocked.

## 6.7 — Initial Owner Bootstrap

Implement the following controlled bootstrap sequence.

1. Craig explicitly provisions the protected control directory and trust binding.
2. Craig opens the private elevated operator in a protected local console.
3. The operator establishes installation and Owner UUIDs.
4. The operator enters `bootstrap_pending`.
5. It creates a 256-bit one-use setup capability with a fifteen-minute expiry.
6. Only the verifier and operation binding enter the control record.
7. The plaintext capability remains in the private operator process and verified TLS exchange.
8. The backend admits only the exact authorized bootstrap operation.
9. An ordinary localhost caller cannot issue, regenerate or use bootstrap.
10. Native Windows WebAuthn creates the Owner authenticator.
11. The backend verifies the registration.
12. A fresh successful assertion from the newly registered authenticator is required.
13. Registration of a public key alone does not complete bootstrap.
14. The private operator generates the independent recovery code.
15. Craig records the recovery code on paper and confirms custody.
16. The Owner identity, verified authenticator, security epoch, durable operation outcome and audit event commit together.
17. The operator verifies the committed result through trusted TLS.
18. The external control record is atomically moved to matching `ready` state.
19. Bootstrap authorization is consumed.
20. Normal administration becomes available.

Existing Project and Repo Account data must remain untouched.

GitHub identities are not converted into the Owner identity.

## 6.8 — Cross-Store Security Transitions

Authenticator/recovery-code changes, bootstrap completion and recovery require a durable cross-store state transition.

Use the following conceptual sequence:

1. Prepare a durable operation.
2. Acquire the installation security guard.
3. Commit PostgreSQL pending security state and admission audit.
4. Set the external control record to pending.
5. Commit the specific PostgreSQL credential/epoch/audit change.
6. Confirm its durable outcome.
7. Finalize the external control record.
8. Reopen ordinary administration only when both sides match the expected ready state.

No database transaction may span:

- Windows Hello.
- External control-file writes.
- Network requests.
- OpenBao operations.
- Other external I/O.

An already-running request must not perform its final write after a conflicting pending security guard has committed.

If a crash, lost acknowledgement or epoch mismatch occurs, the installation remains blocked.

Resume the same durable operation through the private operator.

Do not blindly repeat a credential replacement.

If a completion capability is lost before commit, controlled recovery is required.

A confirmed durable commit may be finalized without recreating the operation.

Retain a newly created native authenticator while its activation is uncertain. Do not delete a credential that may already have committed successfully.

## 6.9 — Lost-Authenticator Recovery

Generate a separate random 256-bit recovery code.

Encode it for paper transcription with an appropriate checksum.

Store only its SHA256 verifier in the external control record.

Use constant-time verification.

Never store plaintext recovery material in:

- PostgreSQL.
- OpenBao.
- Frontend state.
- Telemetry.
- Logs.
- Ordinary files.

Maintain two paper copies in separate secured locations.

Rotate both following a confirmed recovery or recovery-code rotation.

The recovery mechanism must work without:

- An authenticated Owner Session.
- An OpenBao root token.
- An existing Owner authenticator.

### Recovery procedure

1. Craig opens the private elevated operator.
2. The operator verifies the separately held recovery code against the current protected verifier.
3. The operator establishes `recovery_pending`.
4. A fifteen-minute operation-limited completion capability is created.
5. The old Owner Sessions are invalidated.
6. Obsolete authenticators are revoked.
7. The authority epoch advances.
8. A new Windows Hello authenticator is enrolled.
9. A fresh assertion verifies the new authenticator.
10. A replacement recovery code is generated.
11. Craig records the new recovery code and confirms custody.
12. Owner identity remains unchanged.
13. Recovery changes and audit records commit.
14. The control record is finalized.
15. Only the new recovery verifier remains valid.
16. Normal Owner login resumes.

The old recovery code may only resume the same interrupted pending operation.

It cannot initiate another recovery after successful finalization.

If Windows Hello itself requires repair, establish a working platform authenticator before recovery completion.

If the host/control record is lost, recovery requires the current protected nonsecret recovery record, the matching paper code and a newly provisioned trusted host context.

Missing current recovery authority means fail closed, not automatic creation of a new Owner.

## 6.10 — Restoration Procedure

The only supported restoration workflow is the protected operator procedure documented in the existing coordinated PostgreSQL/OpenBao restoration runbook.

Before replacing database or vault state:

1. Establish durable external `recovery_required` state.
2. Block new privileged requests.
3. Quiesce writers.
4. If the backend is running, commit its pending security guard and audit.
5. Persist the external recovery latch.
6. Stop/replace the relevant services and restore data.
7. Never restore an old `ready` control record alongside historical database snapshots.

If the backend cannot establish the database pending guard, verify that all backend writers are stopped before proceeding.

### Post-restore behavior

The backend must deny:

- Owner administration.
- Owner login using historical credentials.
- Runtime authentication.
- Session renewal.
- Enrollment completion.
- Role-scoped operations.

Only safe health/status and narrowly authorized private recovery operations remain available.

Require private Owner recovery and a newly verified Owner authenticator after every database restoration.

Invalidate restored Sessions and WebAuthn ceremonies.

Preserve historical records.

Reconcile:

- OpenBao credential references.
- Current certificate trust.
- Existing revocation information.
- Installation and authority epochs.

No Runtime resumes merely because an old database row says it was active.

A restart during recovery preserves the external latch.

Failed reconciliation leaves the installation blocked.

The supported restoration workflow must not claim cryptographic detection of arbitrary administrator edits or a whole-host rollback that replaces every trust anchor.

## 6.11 — Application Audit

Implement native immutable AuditEvent values and an application-owned audit repository contract.

An audit event should include:

- UUID `uid`.
- Database UTC timestamp.
- Event type.
- Verified actor type and UUID where established.
- Target type and UUID.
- Session UUID where relevant.
- Operation/correlation UUID.
- Outcome.
- Sanitized reason code.

A claimed but unverified identity must remain explicitly unverified.

It must never become the authenticated actor of a failed request.

### Audit coverage

Record:

- Owner bootstrap.
- Owner login and logout.
- Owner authentication failures.
- WebAuthn challenge consumption.
- Owner recovery.
- Authenticator changes.
- Owner Session changes.
- Administrative authorization changes.
- Project Save.
- Repo Account Save/reconnect.
- GitHub authorization and reconnect operations.
- Credential revocation.
- Security-operation transitions.

Do not record:

- Recovery codes.
- Setup capabilities.
- Session secrets.
- CSRF tokens.
- WebAuthn proofs or challenges.
- Passwords.
- Private keys.
- GitHub credentials.
- OpenBao credentials.
- Full request bodies.
- Arbitrary exception text.

Use bounded enumerated reason codes.

### Transactional audit

Successful authority-changing operations and their audit events use the same injected SQLAlchemy Session and TransactionManager.

The audit append occurs before commit.

If the audit append fails, the authority change must roll back.

After a failed operation rolls back, use a fresh bounded transaction to record its failed attempt.

Failure to record a denial must never turn it into success.

Audit failures must not create recursive audit loops.

### PostgreSQL privileges

Grant `lighthouse_runtime`:

- SELECT on `audit_events`.
- INSERT on `audit_events`.

Deny:

- UPDATE.
- DELETE.
- TRUNCATE.
- DDL.

Migration/operator credentials remain separate.

Test privileges using the actual runtime database role, not a superuser or migration account.

Preserve events without automatic deletion in Pass 1.

Retention and purge tooling are outside this increment.

The application audit is not claimed to be a tamper-proof ledger against a compromised database administrator.

## 6.12 — Existing GitHub and Project Administration

Extend existing application workflows without replacing their business logic.

All administrative surfaces must require the authenticated Owner.

### Administrative reads

Require Owner authentication for:

- Project list/detail.
- Repo Account list/detail.
- Credential diagnostics.
- GitHub configuration.
- GitHub attempts and status.
- Candidate records.
- Repository discovery.
- Account connection metadata.

Read-only metadata queries remain read-only.

They must not silently update Owner Session idle activity.

A sealed OpenBao instance must not prevent Owner login or safe metadata inspection.

### Administrative operations

Require an authenticated Owner Session and existing Origin/CSRF/body/error protections for:

- GitHub configuration operations.
- GitHub attempts.
- Poll/cancel/check/discovery workflows.
- Repo Account management.

Require a fresh one-use verification grant for:

- GitHub grant initiation.
- Repo Account Save.
- Account reconnect.
- Project Save.
- Other consequential changes defined by the brief.

### Preserve existing behavior

Preserve:

- Canonical GitHub workflows.
- Provider authorization checks.
- Existing GitHub App identities.
- Existing Repo Account identity semantics.
- Exact numeric IDs.
- Refresh-claim behavior.
- Uncertain-commit reconciliation.
- Credential compensation/freeze behavior.
- Draft and navigation behavior.
- No-store responses.
- Sanitized errors.
- Refusal to automatically replay uncertain POSTs.

Do not convert the existing GitHub-specific CredentialStore into a speculative general-purpose secret API.

Keep GitHub token-pair storage and OpenBao integration within their existing responsibilities.

### External I/O and final authorization

Authorization must be validated at admission and again before consequential local mutation.

Do not keep database transactions open across provider or vault operations.

For example:

1. Establish preliminary Owner authority.
2. End the preliminary database scope.
3. Perform external provider I/O.
4. Begin a new final transaction.
5. Acquire the required installation-security, Session, fresh-verification and business locks in the established order.
6. Revalidate current authority and exact operation.
7. Perform the local state change.
8. Record success audit.
9. Commit.

An Owner revocation during external work must prevent a subsequent unauthorized local commit.

External effects already performed cannot be universally rolled back.

Record uncertain outcomes honestly.

A new Owner Session must explicitly resume an uncertain workflow; an old request cannot inherit a replacement Session.

## 6.13 — Frontend and Native Transport

Update the existing Tauri and React architecture.

Use the native broker for the packaged application's HTTP transport, including metadata requests.

Update `localSession.ts` and existing clients behind their typed interfaces.

Preserve:

- Existing business payloads.
- Exact IDs.
- Navigation.
- Draft behavior.
- Focus handling.
- Cancellation.
- Existing workflow contracts.
- No automatic POST replay.

The WebView must receive only public Session status and approved operation results.

Clear private views/drafts and native security state on logout or expiry.

Do not start administrative metadata or workflow effects before Owner authentication is established.

The browser-only Vite preview remains locked for real administration.

Use packaged debug builds for native authentication and injected test-owned transports for frontend tests.

There is no developer-mode localhost bypass.

Tauri commands must be narrowly scoped.

Permitted examples:

- Login.
- Logout.
- Public Session status.
- Specific validated administrative actions.

Do not introduce arbitrary:

- URL passthrough.
- Shell execution.
- Filesystem access.
- SQL execution.
- Operator-command passthrough.

A remotely loaded page cannot invoke privileged native commands.

## 6.14 — Backend HTTPS and Native Connection

The Pass 1 brief changes the provisional native HTTP transport to verified HTTPS.

Implement:

- Backend TLS configuration.
- Private backend CA.
- Loopback-only backend publication.
- One backend worker.
- Native broker TLS trust.
- Caddy health-upstream TLS trust.
- Docker Compose mounts and health probes.
- Updated Caddy health-upstream configuration.
- Updated deployment preflight.

The native broker must:

- Trust only the configured private backend CA.
- Validate the exact destination.
- Validate the backend certificate.
- Disable redirects.
- Disable ambient HTTP proxies.
- Never fall back to plaintext HTTP.
- Never transmit the Owner Session secret before successful certificate verification.

Trust configuration must remain outside Git and writable only by trusted operators.

Caddy receives only the public backend CA in addition to its existing material.

### Caddy scope

The existing public routes remain exactly the two permitted health GETs.

Do not expose Owner routes through LAN access.

Do not implement Pass 3's upstream client authentication or Machine identity propagation in this pass.

Those remain Pass 3 responsibilities.

Update `docker/caddy/check_deployment.py` and relevant deployment contracts to account for the narrowly required public backend CA.

No permanent Caddy/PKI cutover is authorized without separate Craig approval.

# 7. Database and Migration Requirements

Use the existing persistence architecture:

- PostgreSQL 17.
- Database `lighthousedb`.
- Schema `public`.
- SQLAlchemy 2.x.
- Psycopg 3.
- Alembic.

No SQLite fallback.

No additional database or persistence service.

No startup DDL.

No generic Unit of Work.

No speculative persistence abstraction.

## 7.1 — Alembic

Append new migrations after:

`20261130_02`

Do not rewrite or reset existing deployed revisions.

Expected storage areas:

- `owners`
- `owner_authenticators`
- `owner_sessions`
- `owner_ceremonies`
- `owner_security_operations`
- `installation_security`
- `audit_events`

Each persistent record uses an independently generated UUID primary key named `uid`.

The current external recovery verifier/control state remains externally authoritative.

The PostgreSQL installation-security record provides the corresponding transactional state and epoch.

## 7.2 — Existing Data

Preserve all existing:

- Projects.
- Repo Accounts.
- GitHub numeric identifiers.
- Credential references.
- Project/repository bindings.
- Existing application configuration.

Do not reset data.

Do not recreate existing identities.

Do not rewrite existing Alembic revisions.

Test migrations against both:

- A fresh database.
- An upgraded copy of the existing populated baseline.

Update fixed table inventories in tests and restore procedures.

Explicitly reapply database grants after a restoration that does not preserve ACLs.

# 8. Explicitly Out of Scope

Do not implement any of the following during Pass 1:

- Agent domain expansion beyond existing Owner-independent contracts.
- Agent Runtime.
- Machine Registry.
- Runtime Session authentication.
- Runtime enrollment.
- Runtime cryptographic key management.
- Machine certificate mapping.
- Runtime heartbeat.
- Runtime presence.
- Capability manifests.
- ProjectRole persistence.
- RoleAssignment.
- WorkAssignment.
- Messaging.
- Message delivery.
- Communication Core.
- Automatic dispatch.
- Agent orchestration.
- Agent execution management.
- Codex App Server adapter.
- Dot adapter.
- Automatic task allocation.
- Redis.
- New infrastructure services.
- Separate Windows accounts.
- Separate Windows logon sessions.
- Mandatory isolated Agent workers.
- General-purpose credential storage abstraction.
- New multi-user or multi-tenant functionality.

Pass 1 establishes the Owner security foundation that later passes consume.

Do not implement placeholders for future functionality.

# 9. Required Verification and Acceptance

Testing must use the existing Lighthouse testing architecture.

Reuse:

- Existing PostgreSQL fixtures.
- Existing workflow tests.
- Existing Linux runner.
- Existing Caddy deployment tests.
- Existing failure-injection infrastructure.
- Existing frontend tests.
- Existing native Rust tests.

Do not create a parallel testing framework.

## 9.1 — Python and Linux

Verify the complete Python 3.15/Linux dependency combination early.

Install the selected WebAuthn dependency in the actual supported Linux environment.

Verify:

- Wheel availability or supported build dependencies.
- Dependency closure.
- `pip check`.
- Compatibility with existing FastAPI and cryptographic dependencies.
- Existing lock-file consistency.

Record exact versions and results.

Do not claim Linux compatibility based only on a Windows venv.

## 9.2 — Actual Windows Hello

Prepare and execute the following using a disposable test-owned credential:

- Packaged Tauri application.
- Actual packaged origin.
- Real Windows Hello MakeCredential.
- Real Windows Hello GetAssertion.
- Backend Python 3.15 signature verification.
- Correct user-verification enforcement.
- Cancellation rejection.
- Unavailable-authenticator rejection.
- Incorrect challenge rejection.
- Incorrect origin rejection.
- Credential revocation.

Craig must separately approve interactive Windows Hello ceremonies before execution, even when using test-owned credentials.

Do not enroll or modify Craig's actual production Owner authenticator without explicit approval.

Remove only the known test credential after successful testing.

## 9.3 — Trusted Local Workflow

Run Lighthouse alongside existing Codex and Dot applications under Craig's current Windows account.

Verify:

- Existing Codex workflows remain functional.
- Existing Dot workflows remain functional.
- Existing browser/computer tools remain usable.
- Existing checkouts remain usable.
- GitHub identities remain distinct.
- No account migration or user switching is required.
- No isolated worker is required.

Do not inspect or expose real Owner credentials, real process memory or unrelated secrets.

Do not require same-account Agent processes to fail every file/process access test.

## 9.4 — Owner Authorization

Verify:

- Unauthenticated local callers are rejected.
- Runtime credentials cannot authenticate as Owner.
- Claimed Owner UUID is rejected.
- Forged Origin/CSRF evidence is insufficient.
- Machine certificate identity is insufficient.
- Owner Session expiry is enforced.
- Revoked Owner Sessions are rejected.
- Fresh verification cannot be omitted.
- Owner revocation during external I/O prevents final unauthorized local writes.

## 9.5 — Credential Hygiene

Using test-owned data, inspect:

- React state.
- WebView storage.
- DTOs.
- Native command results.
- Logs.
- API responses.
- Diagnostics.
- Environment files.
- Command-line arguments.

Verify that no Owner Session secret, private key, setup capability or recovery code is accidentally exposed.

## 9.6 — Protected Recovery Control

Test the actual intended Windows privilege levels.

Verify:

- Ordinary unelevated process cannot write the control record.
- Ordinary process cannot change ownership.
- Ordinary process cannot change protected ACLs.
- Elevated private operator can perform the approved operation.
- Backend mount remains read-only.
- Atomic replacement is visible through the mounted directory.
- Missing or malformed state fails closed.
- Windows/WSL durability is correct.

This test does not attempt to strip existing authorized Agent host access.

## 9.7 — Native Command Boundary

Verify:

- Wrong WebView cannot invoke privileged commands.
- Wrong origin is rejected.
- Remote pages cannot invoke the broker.
- Unauthenticated requests cannot obtain Owner authority.
- No arbitrary shell/filesystem/operator passthrough exists.
- Normal application launch does not silently authenticate Owner.
- Correct Windows Hello flow works.

## 9.8 — Loopback Backend Impersonation

Use an isolated test port and disposable test certificates.

Test:

- Wrong CA.
- Wrong hostname.
- Expired certificate.
- Invalid certificate chain.
- Redirecting backend.
- Unexpected destination.
- Ambient proxy configuration.
- Valid private backend TLS.

Verify that the native client sends no Owner Session secret before successful verification.

There must be no plaintext HTTP fallback.

## 9.9 — Owner Session Behavior

Test:

- Successful login.
- One active Session.
- Session replacement.
- Absolute expiry.
- Idle expiry.
- Explicit keep-alive.
- Read-only metadata GET behavior.
- Logout.
- Application exit.
- Windows lock/unlock.
- Suspend.
- Native application restart.
- Lost login response.
- Reauthentication after uncertain outcomes.
- No automatic Save replay.

Do not claim confirmed server-side revocation when the server did not acknowledge it.

## 9.10 — Bootstrap and Recovery

Using test-owned material:

- Bootstrap single-use behavior.
- Bootstrap expiration.
- Concurrent bootstrap attempts.
- Interrupted bootstrap.
- All registered authenticators lost.
- Recovery-code verification.
- Recovery-code rotation.
- Recovery-code replay rejection.
- Interrupted recovery.
- Recovery without an Owner Session.
- Recovery without Bao root.
- Preservation of Owner UUID.
- Missing recovery authority fails closed.

No real recovery code is generated or rotated without Craig's explicit approval.

## 9.11 — Cross-Store Crash Testing

Use disposable control records and databases.

Inject failures:

- Before external pending write.
- After external pending write.
- Before PostgreSQL commit.
- After PostgreSQL commit.
- Before control finalization.
- After control finalization.
- After lost acknowledgement.
- During Windows/WSL restart while pending.

Verify that no intermediate or mismatched state admits ordinary administration.

Verify that a durable completed operation can be reconciled without blindly repeating it.

## 9.12 — Restoration

Using disposable PostgreSQL/OpenBao backups:

1. Create a valid backup.
2. Revoke Owner authenticator.
3. Revoke Owner Session.
4. Consume a WebAuthn ceremony.
5. Restore the historical backup through the protected procedure.
6. Start Lighthouse with reconciliation incomplete.
7. Attempt Owner authentication using the obsolete authenticator.
8. Attempt to use the obsolete Owner Session.
9. Attempt Runtime authentication using obsolete test material.
10. Attempt Session renewal.
11. Attempt enrollment using the consumed authorization.
12. Restart Lighthouse while recovery remains pending.
13. Attempt the same operations again.
14. Complete reconciliation.
15. Repeat all obsolete credential attempts.

Every obsolete credential must remain denied:

- On the first request after startup.
- Before reconciliation completes.
- After restart during recovery.
- After reconciliation completes.

If reconciliation fails, the installation remains blocked.

## 9.13 — PostgreSQL Audit and Concurrency

Use actual PostgreSQL 17.

Verify:

- Successful authority changes and audit events commit together.
- Audit append failure rolls back authority changes.
- Failed attempts use a separate bounded transaction.
- Runtime role SELECT/INSERT privileges.
- Runtime role UPDATE/DELETE/TRUNCATE/DDL rejection.
- Owner revocation racing final Project Save.
- Owner revocation racing final Repo Account Save.
- No database connection remains checked out during provider, vault, Hello or control-file I/O.

Test with the actual `lighthouse_runtime` role.

A migration or superuser connection is not sufficient proof of least-privilege behavior.

## 9.14 — Existing Workflows and Deployment

Verify authenticated:

- Project creation.
- Project modification.
- Repo Account administration.
- GitHub authorization.
- Account reconnect.
- Repository discovery.
- Existing status/poll/cancel/check workflows.
- Existing failure and uncertainty handling.

Preserve exact identifiers.

Verify that sealed OpenBao does not prevent safe Owner metadata access.

Verify that protected GitHub operations fail safely when Bao is unavailable.

Verify updated HTTPS backend health probes and actual Caddy health-only admission.

Any permanent live deployment or PKI cutover requires separate Craig approval.

# 10. Documentation and Deliverables

Update documentation as part of the same pass.

Expected documentation includes:

- Owner authentication architecture.
- Bootstrap procedure.
- Recovery procedure.
- Restoration control procedure.
- Owner Session lifecycle.
- WebAuthn integration.
- Application audit responsibilities.
- Existing Project/Repo Account/GitHub authorization changes.
- Backend TLS trust configuration.
- Operator setup and permissions.
- Windows acceptance results.
- Linux/Python dependency verification.

Update relevant:

- Craig Architecture contracts where general principles require it.
- Lighthouse bindings where product-specific behavior requires it.
- Backend and frontend local contracts.
- Docker/deployment documentation.
- Existing restore runbook.

Do not duplicate standards unnecessarily.

Do not introduce speculative future documentation for Passes 2–5 as though those features already exist.

## Final PR deliverables

The Pass 1 PR must include:

1. Complete implementation.
2. Reviewed Alembic migration chain.
3. Native Owner authentication integration.
4. Protected operator/control implementation.
5. Application audit implementation.
6. Existing administrative workflow integration.
7. Backend HTTPS and deployment configuration changes.
8. Focused unit tests.
9. Actual PostgreSQL tests.
10. Native Windows tests and evidence.
11. Linux/Python 3.15 dependency verification.
12. Updated documentation.
13. Explicit list of acceptance tests not yet executed.
14. Security review and threat-model findings.
15. Exact final commit SHA.

# 11. Roles and Review Process

## Dot — Implementation Owner

Dot owns implementation.

Responsibilities:

- Implement the approved design.
- Keep changes within Pass 1.
- Maintain bounded services and meaningful docstrings.
- Follow existing coding standards.
- Add tests alongside implementation.
- Preserve existing application workflows.
- Maintain migrations and documentation.
- Report blockers and unresolved design decisions.
- Produce the final PR and evidence.

## Codex — Lead Engineer and Independent Reviewer

Codex owns technical leadership and independent verification.

Responsibilities:

- Validate technical choices.
- Review the actual implementation, not just tests.
- Inspect security boundaries.
- Inspect transaction ownership.
- Inspect external I/O and final-write authorization.
- Inspect bootstrap and recovery.
- Review PostgreSQL privileges.
- Review failure injection.
- Verify restoration behavior.
- Review the exact final PR head.
- Identify any divergence from Specification v2.3.

Codex must not independently approve its own implementation.

If Codex implements an explicitly delegated bounded component, Dot or another independent reviewer must review that work.

## Craig — Project Owner

Craig retains:

- Architectural authority.
- Scope approval.
- Live operational authorization.
- Final acceptance.
- Merge authority.

Do not merge without Craig's approval.

# 12. Operational Authorization Boundaries

This prompt authorizes Pass 1 code implementation and disposable test activity.

It does NOT authorize:

- Initial live Owner bootstrap.
- Registration of Craig's production Owner authenticator.
- Generation or rotation of the actual recovery code.
- Changes to current production credential material.
- Live database restoration.
- Live database reset.
- Destructive modification of existing Projects or Repo Accounts.
- Permanent Caddy/PKI cutover.
- Rotation of existing infrastructure secrets.
- Changes to actual GitHub authorization grants.
- Unapproved service restarts or production deployment changes.

Use test-owned credentials, disposable databases, isolated PKI and disposable control records.

When an interactive Windows Hello ceremony is required, prepare the harness and request Craig's explicit approval before performing it.

When permanent operator setup, credential provisioning or live TLS cutover is ready, present the exact operations, expected effects and rollback/recovery procedure for approval.

Do not assume approval from this implementation prompt.

# 13. Completion Criteria

Pass 1 is complete only when:

1. Owner authentication works through the native desktop.
2. Owner authority is enforced across all existing administrative workflows.
3. Owner bootstrap and offline recovery work.
4. Protected restoration control prevents stale authority from being accepted.
5. Owner Session management and fresh verification work.
6. Application audit records are attributable and transactional.
7. Existing Project, Repo Account and GitHub workflows remain functional.
8. Backend/native HTTPS trust works.
9. PostgreSQL migrations and privileges are correct.
10. Windows and Linux verification evidence is documented.
11. All required security acceptance tests pass or have explicitly identified and approved deferred execution.
12. Codex independently approves the exact final implementation head.
13. Craig accepts and merges the PR.

Do not mark Pass 1 complete merely because the database tables, login UI or basic API endpoints exist.

The security and recovery guarantees must be demonstrated.

After Pass 1 is accepted and merged, stop.

Do not begin Pass 2 until Craig explicitly authorizes it.

---

# Final Instruction

Implement Pass 1 as a cohesive, production-quality extension of the existing Lighthouse architecture.

Preserve the trusted local Windows workflow that Craig explicitly approved.

Do not introduce unnecessary operating-system isolation, new infrastructure services, generic abstractions or speculative future functionality.

Prioritize correctness at security boundaries, explicit transaction ownership, recoverable state transitions, attributable audit history and non-destructive integration with existing functionality.

**Dot implements. Codex leads and independently reviews. Craig retains final authority.**
