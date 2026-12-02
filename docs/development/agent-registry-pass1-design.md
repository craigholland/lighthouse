# Pass 1 Technical Design and Security Decision Brief

Status: Selected Pass 1 design authorized for implementation by Craig's
[implementation handoff](agent-registry-pass1-handoff.md). Implementation and
acceptance remain pending; live operational changes require separate approval.

Date: 2026-12-01. Author: Codex, Lead Engineer.

## Purpose and selected decisions

Implement the Owner, audit and recovery foundation required by Agent Registry
[Specification v2.3](../architecture/agent-registry-identity.md). The baseline is development commit
`9e69ea208e9db821aa05ff8169b46c3781f8eb77`; the parent proposal is the
[five-pass roadmap](agent-registry-roadmap.md). The specification remains
authoritative. The decisions below resolve Pass 1's selected technical direction;
platform acceptance must establish that the implementation delivers it.

Craig's 2026-12-01 direction preserves the current Windows workflow and treats
Codex and Dot as trusted local agents. Separate Windows accounts, logon sessions,
desktops or mandatory isolated workers are not required. Owner authentication,
audit and recovery remain required. Craig's subsequent implementation handoff
authorizes this selected direction and disposable testing. Interactive Windows
Hello ceremonies and live operational changes retain their separate approval gates.

| Area | Selected design |
| --- | --- |
| Owner authentication | Windows Hello platform WebAuthn, with required user verification, invoked through Tauri's Rust core and verified by the backend. No Lighthouse password or external identity provider. |
| Local trust and credential custody | Codex, Dot and Lighthouse use the current Windows profile and desktop. Codex and Dot are trusted local agents; their existing authorized tools, credentials and checkouts remain in place. Tauri's Rust core keeps Owner Session credentials outside the WebView as exposure reduction, without a hostile-process containment guarantee. |
| Bootstrap | An explicit private elevated operator procedure authorizes one initial Owner registration and verifies the new authenticator before enabling administration. A short-lived, one-use setup capability is bound to that operation. |
| Lost-authenticator recovery | A separate 256-bit offline recovery code, held on paper, authorizes replacement through the private operator procedure. Recovery preserves Owner UID and rotates the code. It requires neither an Owner Session nor Bao root. |
| Restoration control | A protected external control record, outside PostgreSQL/Bao snapshot rollback, gates privileged requests. Supported restore enters recovery before database replacement and requires new Owner authentication before reopening administration. |
| Audit | Native events persisted in PostgreSQL; successful authority changes and events share one transaction. Failed attempts use a separate bounded scope. The runtime role can append/read events but cannot update/delete/truncate them. |
| Existing administration | Preserve canonical GitHub/account/Project workflows, adding explicit Owner authorization at admission and final local writes. Native HTTPS carries administration; browser CSRF remains supplementary. |

## Trust boundaries

```mermaid
flowchart LR
    O[Human Owner] --> H[Windows Hello]
    H --> N[Tauri Rust Owner broker]
    U[Packaged WebView] -->|Narrow commands and public results| N
    N -->|Verified loopback HTTPS| B[Backend Owner services]
    O --> X[Private elevated operator]
    X -->|Controlled local operations| C[Protected authority control record]
    C -->|Read only trust binding| N
    C -->|Read only mount| B
    B --> P[PostgreSQL state and application audit]
    B --> V[Existing GitHub OpenBao adapter]
    A[Trusted local Codex and Dot on current desktop] -->|API requests require their own authority| B
```

The native broker is a small part of the existing Tauri process, not a new Windows
service or general command executor. It coordinates authentication and reduces
credential exposure; it is not an OS boundary around trusted local Agents.
WebAuthn establishes the independently authenticated Lighthouse Owner.
An OS account or broker process alone never substitutes for Owner authentication.
The separate manual operator binary shares narrow validated interop/transport code,
but requires elevation and a private console. Normal app use never requires elevation.

The backend, Owner profile, trusted local Codex/Dot processes, private operator
program and deployment configuration form the trusted local environment. Every
API request still requires the appropriate authenticated application authority;
network callers, request headers and supplied UUIDs are not identity proofs.
Containment of a compromised local Agent using the Owner's Windows/file/process
privileges is outside the deployment guarantee. Administrative host compromise,
malicious deployment/database administrators and compromise of the Owner desktop
also remain outside that prevention claim. Audit, bounded Sessions and recovery
mitigate exposure; they do not turn the shared desktop into an isolated environment.

## 1 Owner authentication and Sessions

Use Microsoft's native [WebAuthn registration API](https://learn.microsoft.com/en-us/windows/win32/api/webauthn/nf-webauthn-webauthnauthenticatormakecredential)
and [assertion API](https://learn.microsoft.com/en-us/windows/win32/api/webauthn/nf-webauthn-webauthnauthenticatorgetassertion).
The Rust broker owns the Windows Hello interaction and backend authentication
exchange. React receives authenticated/locked/error state and public Owner data.
It receives no Session secret, recovery code or private key.

Set the packaged Windows window's `useHttpsScheme` to true. Select RP ID
`tauri.localhost` and exact client-data origin `https://tauri.localhost`, matching
that packaged origin. Verify the actual window URL before privileged native
commands; permit only the main packaged window, not arbitrary WebViews or remote
pages. Do not treat the origin string as an OS process identity. The native client
constructs WebAuthn client data from backend options; JavaScript cannot supply an
alternative RP, origin, challenge or backend URL. Tauri documents the scheme
setting in its [configuration reference](https://v2.tauri.app/reference/config/#usehttpsscheme).

Select platform authentication, ES256/COSE -7, user presence and user verification
required, and attestation `none`. Verify exact challenge, origin, RP hash, signature,
active registered credential and algorithm on the server. Reject backed-up or
multi-device credentials for this initial platform-credential profile. Do not
claim TPM attestation: attestation `none` does not establish that assurance.
Treat signature counters as supplementary checks under the maintained verifier's
semantics; a counter alone does not establish physical clone prevention.

Use `webauthn==3.0.1` for Python verification. Use the existing locked Windows
crate version `0.62.2` for Win32 interop and `reqwest` version `0.13.5` for native
HTTP, promoting them to explicit narrowly featured dependencies as needed. Update
existing pip/Cargo locks in the implementation; introduce no package manager or
handwritten cryptographic verifier. Actual Linux dependency verification remains
part of Pass 1 acceptance.

### Session policy

- One active Owner Session. Successful login atomically replaces the previous one.
- A server-generated 256-bit opaque bearer secret, transmitted only over verified
  HTTPS. Store its SHA256 verifier and independent Session UID in PostgreSQL.
- Keep the raw secret only in Rust process memory, with redacted diagnostics and
  best-effort buffer clearing. No cookies, Web Storage, frontend cache, environment
  variables, command-line arguments or persistent Session file.
- Eight-hour absolute lifetime and fifteen-minute idle lifetime, evaluated using
  fresh PostgreSQL time. No automatic extension of the absolute lifetime.
- Explicit native keep-alive POSTs may update idle activity while the unlocked UI
  has recent user activity. Metadata GETs remain read-only; rendering/polling does
  not silently keep an Owner Session alive forever.
- Logout, application exit, Windows lock/logoff and suspend discard the native
  secret and attempt revocation. If the server cannot acknowledge revocation,
  expiration remains the bound; the client must not claim confirmed revocation.
  Unlock or restart requires new Windows Hello authentication.
- WebAuthn challenges expire after two minutes and are consumed atomically. Bound
  outstanding ceremonies and authentication rates; excess requests fail safely.
  Successful login and challenge consumption commit with their audit events.

If login commits but its response is lost, require a fresh explicit Windows Hello
login, replacing the unreachable Session. Do not store plaintext Session secrets
to recover a response or automatically repeat a mutation. The native client clears
authentication on rejection and requires a new explicit action.

Use a fresh, one-use WebAuthn verification grant for authenticator/recovery-code
changes, revocation of all Sessions, GitHub grant initiation, account Save/reconnect,
Project Save and any later destructive administration. Bind the grant to Owner
Session, operation UID, exact method/path and SHA256 of the exact bounded request
body bytes, with a two-minute expiry. The broker retains and sends those same body
bytes; no custom canonical-JSON signing scheme is needed. A native confirmation
shows the consequential target before Windows Hello. Verification identifies the
user; the confirmation makes the requested action reviewable. Poll, cancel,
discovery and ordinary metadata reads require a valid Session without repeated
Hello prompts. Atomically claim the grant and record admission before external
effects; reject a repeated claim as held/uncertain rather than rerunning it. For
a final local write, complete that same admitted operation with the state change
and success audit after revalidating authority. For an external-only initiation,
record its outcome separately; an admission event is not proof of provider success.

The [WebAuthn standard](https://www.w3.org/TR/webauthn-3/) and maintained
[Python verifier](https://github.com/duo-labs/py_webauthn) own credential verification.
Opaque Session management follows established
[session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
The timeout values above are Lighthouse policy choices.

## 2 Trusted local workflow and credential custody

Continue using Codex, Dot and Lighthouse from Craig's current Windows account and
desktop. Preserve their normal chat windows, browser/computer tools, separately
authorized development/maintenance access and existing checkouts. Do not migrate
application sign-ins or credentials to new OS profiles, introduce user switching,
or require sandboxed workers, a VM or another machine for this initiative.

Keep Codex and Dot's GitHub App identities, application credentials and checkouts
distinct. These remain application/workflow boundaries within the shared trusted
desktop. They are not Windows process-isolation boundaries. Trusting either local
Agent does not turn its Runtime credential, a localhost request or a claimed Owner
UID into authorization for an Owner-only Lighthouse API operation.

Reduce accidental exposure through native Session custody, redacted diagnostics,
secret-safe files and verified transport. Keep Session credentials out of frontend
storage, Git, ordinary logs and unrelated Agent prompts/messages. These controls
do not guarantee that code with the same local privileges cannot read native
memory or access files already permitted to it. Do not make such OS denial an
acceptance criterion or permanent-activation prerequisite.

Retain the administrator-owned recovery control record and the backend's read-only
mount. Test its private operator workflow using the actual intended privilege
levels. This protects controlled recovery operations; it does not revoke existing
Owner-approved host-management access or promise containment of privileged Agents.
Ordinary host privileges and authenticated Lighthouse authority remain distinct.

Keep Tauri commands narrow: login, logout, public Session status, and an enum of
specific administrative actions with validated identifiers/payloads. Do not add
arbitrary URL, shell, filesystem, SQL or operator-command passthrough to Lighthouse's
broker. This restriction applies to the Lighthouse interface, not to Codex/Dot's
existing tools. A remotely loaded page cannot invoke privileged native commands.
Use reviewed Owner-app builds; do not claim that the application can identify or
contain every process in the shared trusted Windows profile.

Hostile-process containment or another isolated deployment mode would require a
separate future Owner decision. It is outside the present Pass 1 design.

### Authenticated backend connection

Serve the existing backend port through TLS, retaining loopback-only host
publication and one backend worker. The native broker trusts only the configured
private backend CA, validates the exact destination and certificate, disables
redirects and ambient HTTP proxies, and never falls back to plain HTTP. Trust
configuration is outside Git and writable only by trusted operators.

This closes local backend impersonation: another process binding the API port
must not receive a Session secret. A forged certificate, changed destination or
invalid chain fails before Authorization is transmitted.

This deliberately changes the roadmap's provisional native HTTP assumption.
Update backend TLS settings/mounts, container health probes, native transport and
Caddy's health upstream to verified HTTPS. Caddy receives only the public backend
CA in addition to its existing material. Its public routes remain the same two
health GETs; no Owner routes become LAN-accessible. Update deployment preflight
for that narrow public-CA addition. Upstream client authentication and Machine
identity propagation remain Pass 3 work; server TLS alone does not establish them.

## 3 Protected control state and bootstrap

Use a versioned control record in an operator-protected host directory outside
PostgreSQL and Bao snapshots. It contains installation UID, permanent Owner UID,
current authority epoch, initialized flag, recovery-code UID/verifier, expected
database instance identity, mode and any pending security-operation UID/epoch.
It contains no plaintext recovery code, Session secret or private signing key.
Concrete paths, SIDs and certificate bindings remain private machine configuration.

Only the elevated private operator may write it. Both regular native broker and
backend have read-only access. Make the directory/files owned by SYSTEM or the
Administrators group with protected ACLs: no ordinary Owner/Agent WRITE_DAC,
WRITE_OWNER or write permission, and no inherited Creator Owner shortcut. Do not
make the ordinary Owner SID the object owner. Mount the directory read-only
rather than binding a single inode, so atomic replacement
is visible. Use exclusive operation ownership, atomic file replacement and flushed
writes. Reject missing, malformed, unsupported or mismatched state; never initialize
a permissive default. Confirm Windows/WSL durability and visibility in acceptance.

Backend admission requires both control mode `ready` and matching PostgreSQL
installation/Owner/authority-epoch state. Compare the cluster `system_identifier`
from `pg_catalog.pg_control_system()` and the current database OID as additional
replacement detectors. These are [PostgreSQL control data](https://www.postgresql.org/docs/17/functions-info.html#FUNCTIONS-PG-CONTROL-DATA),
not authorization credentials. Grant only the necessary function EXECUTE if the
runtime role needs it, and verify actual nonsuperuser access; grant no general
monitoring/admin role. Revalidate the gate on privileged requests,
not only once during startup. `/health/live` stays process-only and `/health/ready`
retains its DB/schema meaning. A minimal separate recovery-status response exposes
only locked/setup/recovery-required state; privileged operations return a sanitized
recovery-required error while blocked.

### First Owner bootstrap

1. Craig explicitly provisions the private control directory/trust binding and
   opens the protected operator program in a private elevated local console. It
   does not accept secrets through arguments, environment files or captured logs.
2. The operator establishes installation/Owner UUIDs and `bootstrap_pending` mode,
   and creates a 256-bit one-use setup capability, expiring after fifteen minutes.
   Only its verifier and operation binding enter the control record. Its secret
   remains in the private operator process and verified TLS exchange.
3. The backend admits only the exact authorized bootstrap operation. An ordinary
   localhost caller cannot issue, regenerate or use bootstrap merely by reaching it.
4. Native Windows WebAuthn creates the Owner credential. The backend validates
   registration, then requires a successful fresh assertion from that credential.
   A registered public key alone is insufficient bootstrap completion.
5. The private operator generates the independent recovery code. Craig records it
   on paper and confirms custody before completion. Keep a current protected copy
   of the nonsecret control/recovery-verifier record for host-loss recovery.
6. Commit Owner identity, verified authenticator, security epoch, durable operation
   outcome and audit together. The operator verifies the committed outcome over
   trusted TLS, then atomically sets matching `ready` control state, consumes setup
   authority and retains only the current recovery verifier.
7. Normal administration starts with a normal Windows Hello login. The initialized
   flag prevents ordinary bootstrap reuse. Existing Projects/accounts are retained;
   their GitHub identities are not converted into the Owner identity.

### Cross-store transitions and interruption

Authenticator/recovery-code changes, bootstrap completion and recovery use this
same narrow sequence: prepare a durable operation and set PostgreSQL security mode
pending under the conflicting installation guard lock; set external control pending;
commit the specific PostgreSQL change/epoch/audit; confirm its outcome; finalize
external control. Candidate key metadata and operation identity are fixed before
activation. Ordinary privileged requests are blocked while pending. Only the
specifically authorized completion/recovery operation can proceed.

The ordinary UI prepares credential changes after fresh verification; Craig opens
the elevated private operator to perform their control-state transition. There is
no automatic elevation or general operator IPC exposed to the WebView.

For recovery without a Session, the operator first installs a fifteen-minute,
operation-bound capability verifier in the protected record after checking the
paper authority. It authorizes only the designated recovery preparation/completion,
never ordinary Owner endpoints. Thus the backend can commit its pending guard
without requiring a lost Owner Session. Bootstrap is already gated as uninitialized.

The PostgreSQL prepare step commits its admission/gate event with the pending state.
Every consequential write checks that database mode as well as its admitted control
epoch. This closes the interval between the DB prepare and external file update:
an already-running request cannot make a final write after the pending guard has
committed. Completion commits new DB ready state/epoch while the external record
is still pending; normal admission resumes only after both sides match ready.

There is no file/DB distributed transaction. No database transaction spans control
file writes, Windows Hello or HTTP. A crash, expired setup capability, missing
acknowledgement or mismatched epoch leaves the installation blocked. Resume the
same durable operation through the private procedure; do not blindly repeat a
credential replacement or switch the file to ready. If a completion capability is
lost before commit, controlled recovery is required. A commit already confirmed by
its durable outcome can be finalized without recreating the operation.

Security-operation completion uses its narrowly scoped fifteen-minute capability
after fresh verification at preparation; ordinary Project/account requests still
revalidate their two-minute grants at final write. An expired or superseded
completion capability cannot be reused or extended by an ordinary HTTP caller.

Retain a newly created native credential while its server activation is uncertain.
Clean up only that known candidate once its lack of activation is confirmed; do
not delete a credential that may already have committed successfully.

## 4 Lost authenticator recovery

Generate a separate random 256-bit recovery code, encoded for paper transcription
with a checksum for typing errors. Store a SHA256 verifier of the random value in
the external control record and use constant-time verification. Its entropy makes
it a recovery credential, not a human-selected password. Never put the plaintext
in PostgreSQL, Bao, frontend state, telemetry or ordinary files. Recovery material
is separate from the vault's Shamir shares, recovery password and root tokens.
Keep two paper copies in separate secured locations and replace both after a
confirmed rotation. Retain old records only while completing an interrupted
transition; finalized old codes confer no recovery authority.

The private elevated operator requires the trusted OS context plus the separately
held code. It verifies against the current external verifier, enters `recovery_pending`
and creates an operation-limited completion capability. Do not expose an ordinary
HTTP endpoint that accepts the paper code or grants general Owner administration.

Recovery preserves Owner UID, invalidates all Owner Sessions, revokes obsolete
authenticators, advances the authority epoch, enrolls and verifies a new platform
credential, and commits attributable audit. Generate the replacement paper code
before reopening administration and require confirmation that Craig recorded it.
While interrupted, the old code can only resume that same pending private recovery
operation. Once finalized, only the replacement verifier remains valid; old codes
cannot start new recovery. Normal login then uses the new Windows Hello credential.

Recovery works without an existing Owner Session and while Bao is sealed. If
Windows Hello itself needs repair, establish a working platform authenticator
before completion; no password or unauthenticated HTTP fallback appears. If the
host/control record is lost, require the current protected recovery record plus
the matching paper code and newly provisioned trusted host context. Missing current
recovery authority means fail closed, not an automatic new Owner.

## 5 Restoration control and authorization reconciliation

The only supported restore workflow is the protected operator procedure, retaining
the current [separate-volume restore](openbao.md#coordinated-backup-and-restore).
Before replacing database/vault state, it must durably set `recovery_required` in
the external control record, block new privileged requests and quiesce writers.
When the backend is running, first commit its pending security guard with audit;
then persist the external latch before stopping/replacing anything. If it cannot
prepare that guard, verify all backend writers are stopped before proceeding.
It never restores an old ready-mode control file alongside the historical snapshots.
Normal restart leaves the current ready record and matching epoch intact.

On replacement/startup, the gate denies Owner administration, Owner login under
historical credentials, Runtime authentication/renewal, enrollment completion and
role operations until reconciliation finishes. Safe health/status and narrowly
authorized private recovery remain available. Missing/unknown control state and
database-identity/epoch mismatches fail closed before the first privileged request.

Require private Owner recovery and a newly verified Owner authenticator after
every database restore. This avoids having to infer whether a historical Owner
credential was revoked after that backup. Invalidate restored Sessions/ceremonies,
preserve history, and rotate the recovery code. Later passes add Runtime keys,
enrollments, Machine trust and assignments to reconciliation. No Runtime resumes
merely because an old row was active. Reconcile Bao references and current network
trust separately; do not make Bao root an Owner credential.

Only a completed durable reconciliation plus explicit current recovery authority
can set matching new epochs and reopen administration. Restart during recovery
preserves the latch. Failed reconciliation leaves it set. Preserve/export available
current audit history before controlled restore; record any unrecoverable historical
gap honestly rather than claiming that an old DB backup contains later events.

The guarantee covers the supported restore procedure and protected control record.
It is not cryptographic detection of arbitrary administrator edits or a whole-host
rollback that also replaces every trust anchor. Direct in-place restore bypassing
the operator procedure is unsupported. Replacement-instance identity and epoch
checks provide additional detection, not a claim to detect all possible rollbacks.

## 6 Application audit and persistence

Use native immutable AuditEvent values and an application-owned audit repository
contract. An event has independent application-generated UUID `uid`, database UTC
timestamp, event type, verified actor type/UID when established, target type/UID,
Session UID where relevant, operation/correlation UID, outcome and sanitized reason.
Keep a claimed identity in a distinct unverified classification; it must not become
the authenticated actor of a failed attempt.

Never record recovery/setup/Session secrets, CSRF tokens, WebAuthn proofs/challenges,
passwords, private keys, GitHub/Bao credentials, full request bodies or arbitrary
exception text. Use bounded enumerated reason codes. Successful metadata GETs do
not write audit or Session activity as a hidden side effect. Admission denials use
the separate failure-audit path, without entering a metadata write scope. Audit
login, challenge consumption,
bootstrap, recovery, credential/Session changes and consequential administration.

Successful authority state changes and success events use the same injected
Session and TransactionManager. An audit append failure rolls back the authority
change. After a failed operation rolls back, use a fresh bounded transaction to
record its failed attempt. Failure to record a denial never turns it into success;
return a safe error and emit only a sanitized operational diagnostic. Bound the
audit path and rate-limit abusive authentication admission rather than recursively
auditing audit failures.

Grant `lighthouse_runtime` only SELECT/INSERT on `audit_events`; deny UPDATE,
DELETE, TRUNCATE and DDL. Test privileges using that actual role. Migration/operator
credentials remain separate. Preserve events without automatic deletion in Pass 1;
retention/purge tooling is outside this increment. Existing backups protect audit
data as historical data, not an independent tamper-proof ledger. A compromised DB
administrator can alter records; this design does not claim otherwise.

Append Alembic revisions after `20261130_02`. The concrete storage areas are
`owners` (singleton business constraint, UUID PK), `owner_authenticators`,
`owner_sessions`, `owner_ceremonies`, `owner_security_operations`,
`installation_security` and `audit_events`. Each persistent row has its own UUID;
the current recovery verifier/control state remains externally authoritative.
Repositories return native values and share explicitly injected transaction scopes.
No startup DDL, SQLite, generic authentication framework or generic Unit of Work.

## 7 Existing GitHub and Project administration

| Surface | Admission and behavior |
| --- | --- |
| Two public health GETs | Preserve sanitized liveness/readiness and existing LAN route allowlist. |
| Minimal authentication/recovery status and ceremony endpoints | Strictly bounded, purpose-specific; no metadata or administrative capability without successful authorization. Setup/recovery completion additionally requires its private operation capability. |
| Project/Repo Account list/detail and credential diagnostics | Owner Session required. Metadata queries remain read-only; sealed Bao does not prevent Owner login or metadata access. |
| GitHub configuration, attempts, candidate/status reads and all poll/cancel/check/discovery operations | Owner Session plus existing Origin/CSRF/body/error controls. No public CSRF bootstrap becomes Owner authentication. |
| GitHub grant initiation, account Save/reconnect, Project Save | Explicit action, current Owner Session and one-use operation-bound fresh verification. Preserve current provider evidence and uncertain-outcome recovery. |

Use the native broker for the packaged UI's HTTP transport, including metadata.
Change `localSession.ts` and existing clients behind their typed interfaces; preserve
business payloads, exact numeric IDs, navigation, draft behavior and no automatic
POST replay. Clear private views/drafts and native security state on logout or
expiry. Do not start metadata/workflow effects until authentication is established.
The browser-only Vite preview remains locked for real administration; use packaged
debug builds for native authentication and injected test-owned transports for UI
tests. There is no development localhost bypass.

Introduce explicit Owner context into application use cases or a cohesive
administrative service facade; do not put all authorization in HTTP middleware.
Before consequential external work, validate authority in a short scope and end
it. Before each final local mutation, acquire the installation-security guard,
Session and fresh-verification locks in that order, then current account/binding
and business locks. Recheck fresh database time, epoch, Session and exact operation;
retain authorization serialization through state/audit commit. Security changes
take the conflicting guard lock. This defines which operation committed before
revocation; it does not promise to undo an already admitted external provider call.

Read-only queries validate current Owner authority without updating idle state or
using write locks. Normal keep-alive uses its own explicit POST. Pending GitHub
attempts retain Owner/epoch provenance; a newly authenticated Session must explicitly
resume an uncertain workflow. An old request cannot inherit a replacement Session.
Preserve existing credential compensation/freeze behavior when revocation races
with a provider/vault effect. Record uncertain outcomes without inventing success.

## Threat model

| Threat | Required protection or explicit limit |
| --- | --- |
| Local caller forges Origin, CSRF, Owner UID or Machine certificate | No independently verified Owner Session; reject before protected work. |
| Runtime/Agent caller tries an Owner-only API using its own credentials | Reject; local process trust does not substitute for Owner authentication or the required fresh verification. |
| Trusted local Agent accesses files/memory through its existing Windows privileges | Preserve the workflow; hostile-process containment and guaranteed memory/file denial are outside this deployment's claim. |
| A process launches Lighthouse or claims the Owner's identity | Launching an app, sharing a Windows profile or presenting a UUID does not create an authenticated Owner Session. |
| Fake backend binds the loopback port or redirects a request | Exact destination and private-CA TLS verification fail before Session transmission; no redirects/proxy fallback. |
| WebView compromise or malicious page | Narrow origin/window-scoped IPC and native confirmation reduce exposure; compromise of the trusted Owner desktop remains outside the full prevention claim. |
| Assertion replay or altered sensitive action | Single-use challenge/grant, exact operation/body binding, expiry and maintained signature verification. |
| Session theft | Memory-only native custody, TLS, bounded lifetime, revocation/replacement; possession of a stolen valid bearer still grants its authority until invalidated. |
| Lost Hello credentials | Current paper recovery authority plus protected private procedure establishes a new authenticator and consumes/rotates old recovery authority. |
| Historical DB/Bao restore | External recovery latch before privileged startup; fresh Owner recovery; invalidate historical authority. |
| Crash between file and DB transitions | Pending/mismatched state remains closed; durable operation status drives recovery. |
| Ordinary Owner-profile process rewrites recovery authority | Administrator-owned control record denies write/ownership/ACL changes without elevation. An authenticated security request still cannot edit it directly. |
| Audit append fails or attacker edits application audit | Authority changes roll back; runtime SQL privileges deny event mutation. DB administrator compromise is outside the immutability claim. |
| Network/DB unavailable or repeated authentication failures | Bounded requests/rates and safe failures. Availability under local resource exhaustion is not guaranteed. |
| Compromised Agent uses shared-profile or privileged host access to bypass Lighthouse | Mitigation, revocation, audit and recovery have documented limits; this is not a contained hostile-process deployment. |

## Actual Windows verification strategy

Use disposable PG17/Bao/PKI/control directories and test-owned credentials only,
within the current Windows account/session and Codex/Dot desktop workflow. Create
no extra OS identities or sessions. Craig approves Hello ceremonies and any live
cutover separately.
The ordinary deployment, existing saved data and real protected credentials are
never test fixtures. Dot implements the probes/tests; Codex independently checks
the final wiring and evidence. Capture versions, checked commit, effective test
identities/privileges, expected result and sanitized observations.

| Check | Actual execution and acceptance evidence |
| --- | --- |
| Native Hello round trip | Packaged Windows app, selected production origin/profile, real MakeCredential and GetAssertion for a test-owned credential. Verify signature/UV on Python 3.15 backend. Cancellation and unavailable authenticator deny login. Remove only the known test credential afterward. |
| Current desktop workflow | Run Lighthouse alongside the existing Codex/Dot applications on the current Windows desktop. Verify normal chat, browser/tool access and checkouts remain usable without profile migration, account creation or user switching. |
| Owner-only API authorization | A same-account test caller without an Owner Session, including one presenting Runtime credentials, forged Origin/CSRF or claimed Owner UID, is denied. A valid current Owner Session succeeds; required fresh verification cannot be omitted. |
| Credential hygiene | Inspect test-owned frontend storage, DTO/IPC results, logs and API responses for accidental secret exposure. Do not dump real process memory or require same-account Agent memory/file access to fail. |
| Protected recovery control | At the intended unelevated privilege level, test-control write/reownership/ACL changes fail. The authorized elevated operator handles recovery/control transitions; the backend mount stays read-only and sees complete atomic replacements. This is not a test that strips existing authorized Agent host access. |
| Native command boundary | Wrong WebView/window/origin and callers lacking Owner authentication cannot obtain Owner-only API authority or arbitrary broker execution. A normal app launch does not silently log in; the selected Owner verification path still works on the shared desktop. |
| Loopback impersonation | On an isolated test port, replace the test backend with wrong-CA/wrong-host/expired/redirecting servers. The native client sends no Session secret and refuses fallback. Valid private TLS succeeds. |
| Session behavior | Test replacement, idle/absolute expiry, explicit keep-alive, logout, Windows lock/unlock, suspend and native restart. Rejected/uncertain requests never trigger automatic Save replay. Inspect only test-owned network/process data for secret exposure. |
| Bootstrap and paper recovery | Private test console; setup expiry/single use, concurrent attempts, interrupted setup, loss of every registered test authenticator, code rotation/replay and preserved Owner UID. Missing current recovery authority denies completion. |
| Cross-store crash points | Kill test broker/backend before/after pending write, PG commit and control finalization. Include lost acknowledgement and Windows/WSL restart while pending. No stage admits ordinary administration until matching verified ready state. |
| Restoration | Take a test backup, revoke authenticator/Session and consume a ceremony, then restore through the protected flow. Attempt stale authority on the first request before reconciliation, after restart during recovery, and after completion. All obsolete credentials stay denied. |
| Audit and concurrency | Actual PG17 plus runtime-role connections: business/audit atomicity, rollback on audit failure, independent failure recording, SQL update/delete/truncate denial, Owner revocation racing final Project/account Save. No DB connection spans Hello/provider/vault/control-file I/O. |
| Existing workflows and deployment | Authenticated account/Project flows retain exact IDs and uncertainty handling. Owner metadata works with Bao sealed; protected GitHub work fails safely. Verify updated HTTPS health probes and actual Caddy health-only admission before any approved permanent cutover. |

### Readiness evidence from this design investigation

Read-only Windows inspection reported Windows 11 Pro build 26200, WebAuthn API
version 9, and platform-authenticator availability with HRESULT 0. These calls
created no credential and invoked no authentication ceremony. They establish API
availability, not a successful Windows Hello login or isolation boundary.

A separate disposable venv using actual Python 3.15.1 installed `webauthn==3.0.1`
from binary wheels and passed `pip check`. Its exact resolved closure was
cryptography 50.0.2, cbor2 6.3.0, pyOpenSSL 26.4.0, pyasn1 0.6.5,
pyasn1-modules 0.4.2, cffi 2.1.1 and pycparser 3.12. A transient in-memory ES256
probe passed required registration-option generation, one valid synthetic assertion,
and rejection of missing UV, wrong origin, wrong challenge and counter replay.
No generated key or token was logged, saved as a fixture or registered with Windows.
The repository's runtime environment and dependency declarations were unchanged.
These results do not substitute for the actual Windows checks above.

## Implementation scope and approval

Pass 1 changes are bounded to Owner/audit/recovery domain and application contracts,
explicit repository/transaction wiring, new Alembic history, API admission,
Tauri's native Owner broker, existing frontend transport/authentication state,
protected operator/control tooling, backend TLS/health composition and matching
Caddy public-CA handling. Reconcile affected local contracts in that same delivery.
No registry Runtime, messaging, role-assignment or orchestration implementation.

Craig has approved the trusted-local-agent workflow in Specification v2.3 Section
2.5. Separate Windows identities, logon sessions, desktops or isolated worker
deployment are not approval or activation prerequisites. Owner authentication,
audit and recovery remain part of Pass 1.

Craig's implementation handoff authorizes native-only administration with Windows
Hello, paper recovery custody, backend/upstream HTTPS and protected operator/control
implementation. Conduct bounded preflight before substantial implementation; report
material incompatibilities before changing a security boundary. The selected custody
workflow requires private elevation for setup, authenticator/recovery changes and
restoration, while routine administration stays unelevated.

This authorization does not initialize live credentials or permit deployment changes.
Prepare the test harness before requesting approval for interactive Windows Hello,
including disposable ceremonies. Present exact operations, expected effects and
rollback/recovery before requesting permanent operator/ACL/PKI setup or live cutover.
The [handoff and preflight record](agent-registry-pass1-preflight.md) distinguish
completed checks from remaining native, PostgreSQL and deployment acceptance.

Dot is the default implementation owner. Codex owns security review, transaction
and interruption analysis, and independent verification. If Codex implements a
bounded component, Dot or another independent reviewer must review that work.
Craig retains acceptance and merge authority. Stop after the authorized pass.
