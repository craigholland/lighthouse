# Pass 1 Handoff and Technical Preflight

Date: 2026-12-01. Lead: Codex. Implementation: Dot. Acceptance and merge: Craig.

Status: Implementation authorized; preliminary dependency check passed. Native,
operator, persistence and deployment acceptance remain open. No live changes made.

## Authority and delivery

The [Owner handoff](agent-registry-pass1-handoff.md) authorizes only Pass 1 code and
disposable testing under [Specification v2.3](../architecture/agent-registry-identity.md)
and the [selected technical design](agent-registry-pass1-design.md). The
[roadmap](agent-registry-roadmap.md) supplies later sequencing, not authorization
for Passes 2–5. The Owner handoff is copied without substantive edits; only line
endings and trailing whitespace are normalized. The uploaded original is preserved.
Its SHA256 is `94b47baecbd681e79e627d3819d0f517f923a1c951973b91eb68d94af7e45312`.

GitHub and an authenticated fetch both confirmed development at
`9e69ea208e9db821aa05ff8169b46c3781f8eb77`, source tree
`4841a8886decb8c6f2dcb1f048d77498beac4e4b`. No baseline delta was present.
The existing planning checkout contains these documents but no production changes.

Dot must use its own checkout and App identity. Fetch development again, inspect any
delta and preserve existing work. Start one new feature branch from the verified
head. Import the exact documentation preparation commit from
`codex/agent-registry-roadmap` after reviewing it; do not use an old review checkout
as the implementation baseline. Include these documents and the complete feature
in one Dot-authored PR targeting development. No separate planning merge is required.

Codex independently reviews actual implementation, security boundaries, migrations,
transaction/concurrency behavior and evidence against the exact final PR head.
Craig accepts and merges. Publishing an Issue does not prove that Dot has received
or claimed the assignment; automatic dispatch remains unimplemented.

## Scope interpretations identified before implementation

- Handoff Sections 6.10 and 9.12 describe Runtime authentication, renewal and
  enrollment rejection during restoration. Section 8 expressly prohibits their
  implementation in Pass 1. Test fail-closed nonadmission of unsupported Runtime
  requests with test-owned input; do not create Runtime models, keys or enrollment
  services to exercise them. Actual persisted Runtime credential reconciliation
  needs the later Runtime implementation and must not be reported as Pass 1 proof.
  Report this evidence limit explicitly in the final PR; do not silently mark
  future credential tests as executed or defer a required test without approval.
- Section 9.14's Project modification coverage applies to the existing descriptive
  update service under authenticated application authority. It does not authorize
  a new Project editing UI or general update/delete HTTP API. Preserve the existing
  immutable repository/account association and use existing business operations.
- The former proposed-design status is superseded by the Owner implementation
  handoff. Live bootstrap, permanent ACL/PKI setup and cutover remain unapproved.

## Completed preliminary checks

### Repository and Windows availability

The existing locks contain `windows==0.62.2` and `reqwest==0.13.5`. Their explicit
features and compiled interop are still implementation preflight work. The current
Tauri configuration lacks HTTPS-scheme configuration; the existing Caddy upstream
is plaintext. These are the expected changes, not implemented capabilities.

Earlier read-only design investigation on Windows 11 Pro build 26200 reported
WebAuthn API version 9 and user-verifying platform authenticator availability
(`HRESULT=0`, available). A separate Python 3.15.1 Windows venv installed WebAuthn
3.0.1 and passed synthetic assertion checks. These establish library/API availability,
not real Windows Hello, actual packaged origin or native credential custody.

### Actual Linux dependency check

Checked source: development commit above; unchanged `requirements-runtime.lock`.
Used the already-running WSL Ubuntu-22.04 Docker Engine 29.0.0. An initial probe
of the stopped Ubuntu-KEVEN registration failed because its registered disk path
is missing; no repair or restart was attempted. The active environment worked.

Disposable container base, identical to the existing Linux/backend Dockerfiles:

```text
python:3.15.1-slim-bookworm@sha256:57f8539684eacb0932ead2cb9ed1f5fc9a5995a0ed6a8cd48d6819804c9133e6
```

Actual Linux: x86_64, glibc 2.36, WSL2 kernel 6.6.87.2. Python 3.15.1, GCC 12.2.0.
Container had all capabilities dropped, no-new-privileges, one CPU, 768 MiB memory,
no production networks or credentials, and only the runtime lock mounted read-only.
`--rm` removed it after execution. A venv lived entirely inside the container.

Commands executed there:

```sh
python -m venv /tmp/owner-probe
/tmp/owner-probe/bin/python -m pip install --only-binary=:all: -r /tmp/runtime.lock webauthn==3.0.1
/tmp/owner-probe/bin/python -m pip check
/tmp/owner-probe/bin/python -m pip freeze
```

All 20 existing runtime pins remained unchanged. Eight additional packages resolved:

| Package | Version |
| --- | --- |
| webauthn | 3.0.1 |
| cbor2 | 6.3.0 |
| cffi | 2.1.1 |
| cryptography | 50.0.2 |
| pycparser | 3.12 |
| pyasn1 | 0.6.5 |
| pyasn1-modules | 0.4.2 |
| pyOpenSSL | 26.4.0 |

Results: installation succeeded using wheels only; `pip check` reported no broken
requirements. Imports and registration/authentication option generation succeeded.
Six assertions checked RP ID, platform attachment, required registration UV, exact
ES256 algorithm list, attestation none, and authentication RP ID/required UV.
FastAPI remained 0.165.0 and Pydantic remained 2.14.4. No tracked dependency files
were changed by this probe. Dot must pin and verify the complete implementation
closure in both locks; this probe is not a substitute for the full Linux test suite
or signature verification through an actual Windows credential.

## Remaining preflight and dependency order

Before substantial feature implementation, Dot should complete the bounded native
and deployment feasibility checks in handoff Section 5. Prepare the packaged debug
test harness first, with exact origin checks and test-only material. Report material
incompatibilities before changing an approved security boundary.

| Work | Required evidence or dependency |
| --- | --- |
| Packaged native bridge | Actual main-window URL, HTTPS scheme, constrained IPC and compiled Windows WebAuthn interop; public results only. Actual Hello follows explicit Craig approval. |
| Native/backend TLS | Disposable CA/server certificate and fixed loopback destination; reject bad CA/host/expiry/chain, redirects/proxies and plaintext fallback before sending a bearer. |
| Control directory | Disposable protected directory, actual elevated/unelevated privilege tests, read-only backend directory mount, atomic replacement visibility and durability through WSL. Prepare any required elevation step for Craig first. |
| Caddy upstream | Disposable verified HTTPS upstream, only public backend CA added, unchanged two health GETs, updated strict deployment preflight. No permanent cutover. |
| Durable authority | Append Alembic revisions after 20261130_02; singleton Owner, epochs, operation states, independent UUIDs and least-privilege grants. Prove fresh and populated upgrade preservation. |
| Services and audit | One injected Session/TransactionManager, state plus audit atomicity, actual runtime-role restrictions, fresh authority at final writes and no connection retained over external I/O. |
| Existing administration | Native-only authenticated transport behind typed clients, read-only GETs, explicit keep-alive and fresh one-use grants; preserve identifiers, uncertainty handling and drafts until lock/logout. |
| Recovery and restore | Disposable PG/Bao artifacts and control records; crash points, lost acknowledgements and obsolete Owner authority denied before/during/after reconciliation. Preserve permanent Owner UID. |

The sequence is internal to one coherent feature PR. It does not authorize separate
implementation milestones, an unrelated framework or early live deployment.

## Operational gates and review evidence

No real Owner credential, recovery code or production trust material was created.
No live service was stopped, restarted, migrated or reconfigured. No existing
Project, Repo Account, GitHub authorization or vault content was changed.

Interactive Windows Hello needs Craig's explicit approval even for disposable
credentials. Present a ready harness, exact test cases, effects and known-credential
cleanup first. Permanent operator/control provisioning, actual bootstrap/recovery,
live restores, PKI/Caddy cutover and service restarts need separate concrete approval.

Final evidence must identify exact commands, OS/interpreter/library versions,
checked source head, actual SQL role, executed cases and unexecuted cases. Unit/fake
results do not establish Windows ACLs, native authentication, PostgreSQL concurrency,
actual TLS or restoration acceptance. No CI evidence is claimed.

## Dot's bounded preflight on KEVEN

The Dot GitHub App independently verified development at
`9e69ea208e9db821aa05ff8169b46c3781f8eb77` and imported its direct documentation
child `102461097ac66d3022d923c0233d977eb033fb38` unchanged. Git whitespace and 73
relative link paths in the changed documentation passed. Fragment targets were
not part of that link-path check.

- **Packaged origin and native interop.** An offline release probe built on
  Windows with Rust/Cargo 1.93.0, Tauri 2.13.0 and Windows crate 0.62.2. The
  packaged main window reported `https://tauri.localhost/` via IPC with
  `useHttpsScheme: true`, consistent with the selected `tauri.localhost` RP ID.
  The `Win32_Foundation` and `Win32_Networking_WindowsWebServices` features
  compiled the native WebAuthn registration, assertion and cleanup symbols.
  Noninteractive Windows API v9 reported a user-verifying platform authenticator
  available. This is not evidence of credential creation, signature verification
  or acceptance of the RP by Windows Hello during a real ceremony.
- **Pinned Windows HTTPS.** A Reqwest 0.13.5 probe with defaults off and Rustls
  used a configured CA as its only root, an exact loopback HTTPS request target,
  no proxies and no redirects. The valid TLS peer received a synthetic marker even
  with an ambient proxy configured. Wrong CA, wrong host, expiry, missing chain,
  plaintext peer, alternate destination and explicit HTTP did not receive a
  marker. A verified peer's redirect was returned without a second request.
  Ports were ephemeral and no production CA or credentials were used.
- **Caddy HTTPS health upstream.** Ubuntu-22.04 WSL and Docker Engine 29.0.0
  ran the cached Caddy candidate on an isolated internal bridge with the pinned
  CPython 3.15.1 image as its synthetic backend. With a public backend CA and
  verified upstream name, the two bare health GETs went through client mTLS and
  HTTPS upstream; the admin path, query and non-GET were denied and the caller
  Authorization header did not reach the backend. The first test fixture had
  unreadable synthetic keys; the corrected rerun passed. No host ports were
  published, and the containers and bridge were removed. This did not install
  permanent Caddy configuration or exercise the application's final Compose stack.
- **Protected Windows record and WSL visibility.** With Craig's explicit UAC
  approval, a disposable ProgramData directory and both record versions were
  owned by Administrators, with a protected ACL. The actual unelevated token
  could read but could not open for write, create a sibling, change owner, or
  change the ACL. The first observer stopped on the expected WSL write error
  before it could verify the replacement; the timed-out operator cleaned up.
  The corrected rerun on the same Windows profile passed with container
  UID/GID 10001:10001. It read version 1, rejected a write as read-only, and saw
  the elevated operator's flushed atomic replacement both in the existing
  directory mount and after starting a separate container with a fresh mount.
  The probe directory and container were removed. This does not establish
  durability across Windows/WSL restart or abrupt power loss. No live service
  restarted and no interactive Windows Hello operation ran.
## Initial implementation checkpoint

The ready-only control-file reader and native database/control comparison are
a foundation, not an activated authentication path. Five synthetic tests in
tests/test_owner_control.py passed on Windows and Ubuntu-22.04 WSL using the
pinned Linux container, both with CPython 3.15.1. Run with
python -B -m unittest discover -s tests -p test_owner_control.py -v.
Those tests do not prove application wiring, authorization, audit or recovery
transactions. The real platform checks above are separate evidence.

## PostgreSQL implementation checkpoint

The additive `20261202_01` migration preserves existing Projects and Repo
Accounts and does not create an Owner or ready state. Database constraints
enforce one Owner and one installation guard; runtime grants cannot replace
their identifiers. A shared lock on the guard fences a concurrent transition
until the admitting transaction ends. The read adapter obtains actual cluster
and database identifiers from PostgreSQL rather than from a restored row.

Audit INSERT and the caller's existing domain writes use the same explicit
transaction. The runtime role has SELECT/INSERT only on the audit table.
A duplicate audit append rolled back a preceding Repo Account insert. The
actual nonsuperuser `lighthouse_runtime` role was denied audit UPDATE, DELETE,
TRUNCATE, ALTER and CREATE. This does not yet prove auditing at live service or
route boundaries.

The fresh database initialization hook grants only EXECUTE on
`pg_catalog.pg_control_system()` to `lighthouse_runtime`. An already provisioned
deployment needs that same explicit, database-scoped grant by the function
owner before activation; the nonsuperuser Alembic role does not grant it.
No such grant was applied to existing or live databases.

A throwaway internal Docker network, PostgreSQL 17 and the cached Linux
verification image ran backend unittest discovery with the source mounted
read-only. For Owner role cases the harness set `LIGHTHOUSE_TEST_OWNER_RUNTIME=1`
and provisioned a test-only `lighthouse_runtime` login and the exact function
grant. Result: 253 tests discovered, 244 passed, nine skipped (external
deployment tests outside this harness), zero failures or errors. The first
regression run exposed the expected-table inventory assertion and a DSN fixture
without a synthetic password; both were corrected before the final run.
The populated upgrade case preserves the existing identifiers and fields.

## Owner Session implementation checkpoint

The `20261202_02` migration adds digest-only Session storage with a partial
unique index allowing one unrevoked Session per Owner. The runtime role can
update the activity and revocation clocks but not identity or verifier. The
Owner Session service reads external control state before opening its SQL
scope, then checks installation binding and fresh database time. Read-only
validation does not extend idle expiry. Explicit keep-alive moves only the idle
clock; logout and its audit event share a transaction. Session admission for a
final write can hold the installation and Session row locks in the caller's
transaction. No HTTP route enables this service yet, and no actual bearer or
credential was issued.

The same disposable Linux/PG17 suite ran 256 tests: 247 passed, nine skipped,
zero failures or errors. The new cases checked absolute and idle boundaries,
epoch and revocation denial, replacement with the actual runtime role, explicit
idle updates, no checked-out connection during control read, and audited
logout. It did not perform Windows Hello, final application integration or
protected restore acceptance.

## Owner WebAuthn login checkpoint

The pinned WebAuthn 3.0.1 adapter verifies signed ES256 registration and assertions
for the exact packaged origin/RP and requires both user presence and verification.
Registration uses none attestation (no provenance claim); the adapter rejects
backed-up or multi-device credentials and assertions from a different origin,
RP, challenge, key, or Owner handle. The cached Linux verification image was
extended with the pinned public binary-wheel closure; pip check passed there and
in a disposable Windows Python 3.15.1 environment.

Migration `20261202_03` persists Owner public keys and two-minute login challenges.
The service caps issuance at eight per Owner per window, reserves one attempt
per challenge before verification, releases the connection for crypto, then
revalidates the installation, expiry and credential counter. Consumption, counter
advance, replacement Session, and audit commit together. The bearer is not stored
in PostgreSQL and is returned only after commit. A failed cryptographic proof is
recorded as unverified without logging the proof. Protected initial enrollment,
fresh-operation grants, and all HTTP/native routes remain unwired in this checkpoint.

Three synthetic ES256 adapter tests passed on Windows. The disposable Linux PG17
suite discovered 260 tests, 251 passed, nine external deployment cases skipped,
zero errors or failures. The real nonsuperuser role exercised challenge replay
denial, failed user verification, one-time attempt reservation, signed login and
digest-only Session issuance. The fixture created an ephemeral key in memory and
registered only its public material in disposable PostgreSQL. No Windows Hello
ceremony, live rollout, or protected restore was performed.

## Fresh operation checkpoint

Migration `20261202_04` persists step-up verification separately from login.
A two-minute grant binds canonical Owner Session and epoch to the operation
UUID, exact method/path and SHA-256 of the original body bytes. The proof
reserves one verification attempt, verifies the enrolled key outside SQL,
and records verification and counter change together. Claim is one-way and
audited; repeats require reconciliation instead of rerunning an effect. Final
local writes can revalidate the claimed grant and current authority and commit
the actual outcome and audit with the write.

The disposable PG17 run discovered 260 backend tests, of which 251 passed
and nine external deployment checks skipped. The signed synthetic credential
exercise now also checks wrong method, refusal before verification, distinct
digests for equivalent JSON, repeat claim, failed local transaction rollback
and rejection of final writes after Session revocation. This is not evidence
that native or administrative HTTP routes already enforce the grant.

## Owner HTTPS transport checkpoint

The production module entry point now requires absolute server-certificate,
key and protected control paths, runs Uvicorn with TLS and proxy headers
disabled, and installs the Owner boundary. Native session and fresh-proof
routes have bounded exact JSON, sanitized errors and no-store. Protected
reads require a current Owner bearer. Existing write workflows are held
closed until each has an in-transaction final authorization fence; this
checkpoint is not releasable. Legacy service test assembly is not a production
entry point. The Docker readiness probe pins only the backend CA. Caddy
continues to admit the same two bare health GETs, sending them over verified
HTTPS and having no access to the backend key or Owner control record.

A disposable PG17 suite ran 265 tests: 256 passed, nine optional deployment
cases skipped, no failures or errors. An isolated real Caddy instance using
the exact candidate Caddyfile and a synthetic TLS backend passed both health
GETs, denied query/admin/other methods, stripped the caller authorization
header, and was cleaned up with its bridge. No permanent config was applied.

## Administrative workflow checkpoint

Project Save and Repo Account Save now claim the exact raw HTTPS body and
operation before vault/provider work, resample protected control outside SQL,
and revalidate the current Session and claimed grant in their final write
transaction. Success audit and grant outcome commit with the domain write.
Authorization initiation also claims before the provider call and records
its observed outcome separately. Existing authenticated workflow steps are
admitted by explicit path. Retained credential refresh validates current
Owner authority before claim and again before returning the binding to ready;
failure compensation cannot install a stale ready state.

The full disposable Linux PG17 suite discovered 266 tests: 257 passed,
nine deployment cases skipped. The actual Project HTTP workflow denied a
changed byte and a replay, committed its success audit, and denied a second
Project write after Session revocation during fake provider observation. The
observed provider call held zero database connections. Existing Repo Account
generation and compensation regressions passed; native packaged workflows,
interactive Hello, protected enrollment and restore acceptance remain pending.

### Native transport and assertion building blocks

On the isolated Windows checkout, eight focused Rust tests passed for the
pinned numeric-loopback TLS client, response bounds, typed command inventory,
exact decimal repository IDs and Windows platform assertion option checking.
The pinned verifier emitted the expected assertion JSON in a disposable
network-disabled Linux container. The Windows tests never opened an
authenticator prompt. The TLS client and typed operations are not yet reachable
from frontend IPC at this checkpoint. Packaged application composition, Windows
lock/suspend handling and Owner-assisted native acceptance remain unverified.

### Packaged Owner broker composition

The Windows application now has a locked initial Workspace, an explicit Owner
sign-in command, fixed-origin native navigation and IPC, native-only bearer
and CSRF handling, and operation-bound fresh verification for administrative
writes. Tests cover origin, stale session generations, exact request bytes,
native confirmation text and lock/logoff/suspend message classification. A
Windows lock/suspend notification discards the native bearer and requests
revocation; it never grants access on unlock/resume. The frontend drops its
Workspace subtree when locked and ignores late sign-in replies. Browser
preview remains locked. The production asset check found the native IPC calls
and no direct loopback HTTP transport or frontend CSRF handling.

On the isolated Windows checkout: thirteen Rust unit tests and 162 frontend
tests passed; frontend type checking and Vite production build passed. Native
release-mode compilation with Tauri's custom protocol passed offline. No
Windows Hello prompt, real account operation, suspend or restart was performed.
Packaged interactive and disposable cross-store operator verification remains
separate from these unit/compiler checks.

### Protected control-transition envelope

The private version-one parser now distinguishes ready, bootstrap pending,
security pending, recovery pending and the restore latch. Only exact ready
state can reach ordinary Owner admission. An operator capability binds to the
one named operation, mode, measured database identity and authoritative
fifteen-minute time window; neither that proof nor its verifier is public.
The local HTTPS status reports only locked, setup required or recovery
required, never an identity, verifier or mutable operation. This is not a
durable operator workflow yet: no operation can be prepared or completed
from the new authority value alone.

Nine focused Windows control tests passed. The disposable PostgreSQL 17
backend suite discovered 271 tests: 262 passed and nine external-deployment
checks were skipped. No Windows credential or live state was touched.

### Durable operator admission

Migration 20261202_05 adds the protected operator journal without creating an
Owner. It pins the operation, mode, installation and Owner identity, epoch,
actual PostgreSQL identity and the capability verifier/expiry. The journal
admits only one unresolved operation. A PostgreSQL transaction-scoped lock
serializes bootstrap before an installation row exists. Recovery locks the existing
installation guard, changes it to recovery pending and commits an admission audit
with the journal insert. An exact retry only observes the same admission. No
admission alone can activate a credential, issue a Session, or reopen the gate.

In the disposable PostgreSQL 17 runtime-role suite, 274 tests were discovered:
265 passed, and nine external-deployment checks were skipped. This included
independent transactions contending for the bootstrap lock, schema/metadata
agreement, invalid proof, admission and audit-rollback behavior and journal
deletion/alteration denied to the nonsuperuser role. The ceremony, final outcome
and operator executable are not yet wired in this checkpoint.

### Verified protected enrollment

Migration 20261202_06 and the protected enrollment service now reserve exactly
one registration attempt and one separate assertion attempt in PostgreSQL.
The maintained verifier runs outside SQL, and a fresh protected snapshot and
database guard are checked before final commit. Bootstrap creates the Owner only
with verified authority; recovery preserves the Owner, advances the external
epoch rather than a restored historical epoch, and retires previous keys,
Sessions and login challenges. Success audit and the exact receipt commit
together. Ordinary admission remains blocked until the operator finalizes the
external state. The receipt is read-only and requires the exact protected
operation and corresponding capability proof. PostgreSQL stores only the new
recovery-code UID, not its paper secret or verifier.

Real disposable PostgreSQL 17 verification: 277 discovered, 268 passed, nine
external-deployment checks skipped. Tests exercised synthetic ES256 registration
and distinct candidate assertion, no open SQL connection over cryptography,
burned invalid proof, replay refusal, lost acknowledgement via scoped receipt,
and recovery from historical authority with prior credential/Session/challenge
retirement. No native credential or production state was used. Private HTTP
operator transport, elevated console and restore orchestration remain separate.

### Private operator transport

The local TLS boundary initially accepted four operator enrollment POSTs. They use
a distinct canonical capability header, bounded exact bodies, no browser Origin
or cookies, and no normal Owner Session bearer. The receipt never carries the
paper code, its verifier, or a Session. The native bindings fix the relying
party, Owner handle, ES256, platform user verification and no attestation; the
private client pins the same local TLS destination and checks the exact operation,
database, epochs and paper-code UID in the receipt before finalization.
The ordinary desktop has no operator IPC or browser fallback. The native
registration/client helpers are compiled in unit tests pending the separate
elevated console integration.

Disposable PostgreSQL 17 full suite: 278 discovered, 269 passed, nine external
deployment checks skipped. Windows offline Rust suite: sixteen passed. Native
registration schema was compared with actual synthetic pinned verifier output.
No Windows credential was created, and neither the private client nor backend
was launched against a production endpoint.

### Private Windows operator composition

The separate feature-gated Windows operator, not a WebView command, verifies
an elevated token and an unredirected visible console. Trust files live at
the fixed system ProgramData location. The operator creates protected
Administrators-owned directories/files with SYSTEM access and read-only
ordinary access, refuses reparse points and ACL mismatches, and uses an
exclusive operator lock plus same-directory flushed write-through replacement.
Both the operator and normal desktop verify the protected location and ACL
before loading the public pinned CA. The operator accepts no arguments;
it requires explicit trust installation and either intentional bootstrap or
current paper-authorized recovery. A new 256-bit paper code is confirmed
through hidden input before enrollment. Only its verifier is saved. A held
Finish is never repeated; only a matching receipt can finalize state.

Offline locked Windows checks passed for both targets: 11 operator-oriented
and 14 desktop-oriented tests, and native release-mode compiler checks.
This did not execute the elevated operator, create a credential, run Windows
Hello or modify the system trust directory. Restore coordination and recovery
from an abandoned/lost private operation still require implementation and
disposable acceptance before delivery.

### Database-first restore guard

The private operator now supports PREPARE-RESTORE without exposing a restore
execution command. It stages an exact protected intent outside both stores,
confirms the audited PostgreSQL guard under the conflicting installation lock,
then flushes the durable external recovery-required record before quiescence
and any replacement. If acknowledgement is missing, only the exact scoped
read-only receipt can finish writing that external latch; the original write
is not replayed. The existing coordinated separate-volume procedure now links
to the required [operator runbook](owner-operator-runbook.md).

Disposable PostgreSQL 17 full suite: 279 discovered, 270 passed and nine
external deployment checks skipped. The new guard test proves unauthorized
or changed intent is rejected, audit failure rolls back the guard, matching
receipt is read-only, and ordinary admission is denied even before the
external latch changes. Native Windows offline test suites passed for both
targets (11 operator and 14 desktop). No real restore, credential creation,
Windows restart/suspend or protected path write was executed.

### Interrupted private enrollment

The operator now stages an exact new paper-code UID and verifier while the
new paper code is confirmed. A separate per-operation proof can be recovered
from that code after the console exits; no code or plaintext capability is
stored. CONFIRM-ENROLLMENT uses only the authentic durable receipt, does not
repeat Finish and does not open Windows Hello. RETIRE-ENROLLMENT is explicit
and requires the exact prior pending scope, paper authority, fresh database
time and a known uncommitted operation past expiry. PostgreSQL retains the
retired row and one successful audit event and never opens either admission
gate. Committed or unrecognized operations remain held. A missing or
unmatched local stage/receipt still requires controlled investigation.

Disposable PostgreSQL 17: 280 discovered, 271 passed, nine external-deployment
checks skipped. Windows offline: 12 native operator and 14 desktop tests
passed. No live secrets, protected path writes or real Windows Hello, restart
or restore were used in these checks.

### Historical PostgreSQL restore regression

On KEVEN's Ubuntu-22.04 WSL, PostgreSQL 17.12 produced a custom-format
backup from a migrated disposable database while its old synthetic ES256
authenticator, Session and pending challenge were valid. The source then
consumed that challenge, revoked the authenticator, advanced the authority
epoch, and committed the audited DB restore guard followed by the external
latch. The test restored the backup into a fresh database with the same
measured cluster identifier and a different measured database OID. Using
the real Owner API middleware and non-superuser runtime role, the first
request and a separate fresh app/connection-pool start rejected the restored
bearer; the old assertion was also rejected. Even a historical ready record
with matching epoch was held when its database OID differed.

Synthetic signed recovery preserved the Owner and installation UIDs and
advanced the external epoch from 2 to 3, rather than the backup's epoch 1.
Admission stayed held after the DB committed, until the matching external
ready record was installed. The old bearer/credential/challenge remained
denied, and a new signed login succeeded. The regression is
`tests.test_owner_restore_postgres`; run against an explicitly disposable
PostgreSQL runtime-role fixture with PostgreSQL 17 pg_dump and pg_restore on
PATH. The test uses no existing database, live credential, Windows Hello,
actual host restart, Windows ACL changes or restored Bao state. The earlier
separate ACL preflight is not a claim of restart/durability acceptance.

### Interactive Windows Hello and final review boundaries

On KEVEN, after explicit Owner approval, one release-built disposable Tauri
app ran at `https://tauri.localhost/` (Windows WebAuthn API 9, platform UV
available). It used the unchanged native enrollment and assertion adapters
from this branch. Real Windows MakeCredential and GetAssertion succeeded
for one generated fixture Owner, and the Python 3.15.1 backend verifier
validated the registration, signature and required verification flag via
a private test-only pipe. The third prompt (the cancellation trial)
returned no proof. Windows reported successful deletion of the exact
created credential ID; the fixture exit was successful and left no
cleanup receipt. The installed app, production credentials and deployment
were not used. Wrong origin, wrong challenge and absent user verification
have synthetic regression coverage, not separate real Hello trials.

The final disposable PostgreSQL 17.12 run discovered 281 tests: 272 passed
and nine were skipped because no external test OpenBao vault was configured.
Previously verified on this branch were 12 native operator tests, 14 native
desktop tests, 162 frontend tests and the offline frontend/release build.
The restore restart in the PostgreSQL regression is a new backend application
and connection pool, not an operating system, WSL or Docker restart.

Not established by this implementation review:

- The real unavailability branch of the Hello platform prompt and a full
  installed desktop/broker/backend credential-hygiene walkthrough.
- Live desktop transition tests (interactive lock/unlock, suspend/resume or
  reboot) and a Windows/WSL restart while an operator operation is pending.
- Full process-kill coverage at every native control/SQL interruption point;
  the branch has automated journal, rollback, no-replay and receipt checks.
- An end-to-end exercised elevated operator ceremony or restore of both
  PostgreSQL and OpenBao; restore coverage here is actual PostgreSQL plus
  synthetic signed reconciliation and the fixture-controlled external latch.
- External-vault integration, physical-client ingress probe or full
  production-version workflow rehearsal and operational cutover.
- Persisted Runtime-credential reconciliation belongs to later work. Pass 1
  adds no Runtime authentication, role-scoped authority or orchestration.

The application-level boundary does not defend against a malicious Windows
administrator, simultaneous rollback of all trust anchors or arbitrary
same-account process inspection. Repo/Project mutations retain separate
external side-effect and final local commit boundaries; uncertain outcomes
are not replayed automatically. Independent security review and Owner
acceptance remain separate from this disposable evidence.
