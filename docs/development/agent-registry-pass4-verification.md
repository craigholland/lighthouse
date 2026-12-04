# Agent Registry Pass 4 verification

## Authorization and starting point

Craig explicitly released G1 in [Issue #75](https://github.com/craigholland/lighthouse/issues/75)
at the final design commit `5efcc2191f69f788c45ad8a07d83be0587b2095a`.
That release supersedes only the preparation-stage G1 status in the immutable
[handoff](agent-registry-pass4-handoff.md). All nine design decisions remain binding.
G2 actual-Agent acceptance and G3 production activation are pending; neither is
released. Private Windows Hello/UAC actions are separately gated.

Re-fetched `development` at `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`,
with its source tree matching the independently reviewed Pass 3 head
`60deb39c14f7ef734ffdc0b7330f9c10bbf3c872`. The only Alembic head before
implementation was `20261202_09` (11 revisions). The isolated branch
`dot/agent-registry-pass4` retains all five approved design commits unchanged:
`9542ec1`, `7b7f7f8`, `1681d40`, `60d038d`, and `5efcc21`.
The design diff touches seven documentation paths; the archive tree is unchanged.

## Local checkpoint

This checkpoint is not the integrated acceptance matrix. The initial work
introduces native binding and presence values, narrow storage contracts, and
the typed issuance fingerprint. It has not yet wired these capabilities into
the Runtime API or production composition.

| Check | Command / environment | Result |
| --- | --- | --- |
| Development and approved design ancestry | Git 2.52.0.windows.1: `git merge-base origin/development origin/pr-76-g1` and `git log --reverse --oneline origin/development..HEAD` | Exact baseline and the five reviewed commits. |
| Documentation diff | `git diff --check origin/development...origin/pr-76-g1` | Passed. |
| Migration topology | Python 3.15.1 / Alembic 1.20.1: `build/dot-pass4-venv/Scripts/python.exe -m alembic heads` | One head, `20261202_09`; command connects to no database. |
| Native values and typed issuance | Python 3.15.1 / Pydantic 2.14.4: `build/dot-pass4-venv/Scripts/python.exe -W error::ResourceWarning -m unittest tests.test_runtime_pass4_foundation -v` | Five tests passed. |
| G1 integrated acceptance | See the [handoff](agent-registry-pass4-handoff.md). | Pending. |
| G2 and G3 | Actual Agent context/model and production activation. | Pending, not authorized or run. |

The existing checkout `.venv` ran Python 3.14.2 and lacked Alembic; it was
not reused or changed. A separate ignored Python 3.15.1 environment was
prepared with `-m pip install --disable-pip-version-check -r requirements-dev.lock`.
The Windows Docker CLI could not reach Docker Desktop's engine; the
`Ubuntu-KEVEN` WSL registration pointed to a missing VHDX.
The prior disposable environment in `Ubuntu-22.04` still exposes the isolated
verification images. No host configuration was changed to work around these failures.

## PostgreSQL foundation checkpoint

- On the pre-migration checkpoint `b69e6af0fdf4a44fb295602ae5d8b77d5044ab58`,
  the full disposable suite found 353 tests: 344 passed and nine external
  OpenBao checks were skipped. The WSL `Ubuntu-22.04` fixture used Python
  3.15.1 and PostgreSQL 17.12 (Debian 17.12-1.pgdg12+1), with no published PG
  port and no production inputs.
- Appended `20261202_10` after `20261202_09`. The populated backfill preserves
  the original Session row, original expiration, fence and available hash.
  It does not attach a legacy Session to an integration. The runtime-role
  closure check verifies same-transaction current-verifier redaction and
  preservation of the separate original recovery verifier.
- Two focused populated-backfill and closure tests passed. An initial full
  regression with the new migration found 355 tests: 345 passed, nine
  skipped, one failed. The exact-schema expectation still listed only the
  original tables. The corrected inventory retains the UUID/default checks
  and Alembic metadata comparison and lists exactly the two new tables.
- Two focused schema/Owner tests passed after correction. The Owner test
  uses a synthetic exact-body WebAuthn claim and real PostgreSQL, with no
  interactive Windows Hello. It checks atomic audit and stale-revision
  denial. It does not mount an application or native action.
- Full rerun: 356 tests, 347 passed, nine external OpenBao skips. Each
  PostgreSQL fixture verified the disposable container and internal
  network were absent after cleanup.

Linux command: from the isolated checkout via `wsl -d Ubuntu-22.04 -- python3`,
run the named disposable `pg-suite.py` harness with its pinned Linux
dependency overlay and no unittest selectors (invokes
`python -W error::ResourceWarning -m unittest discover -s tests`). Each test
uses its own generated database; the runtime integration tests use a
restricted fixture role. No connecting to a running Lighthouse database.

The binding service is not yet mounted. In particular, a bound Session's
signed integration echo, current-lease consumers, and full expiry and
restoration redaction remain to be assembled before G1 acceptance.

## Protected client start

Focused command on Windows: `build/dot-pass4-venv/Scripts/python.exe
-W error::ResourceWarning -m unittest tests.test_runtime_request_preparation -v`.
Two checks passed using an ephemeral P-256 software fixture and the existing
RFC 9421 verifier: exact unchanged body and origin, redacted request
representation, correct proof verification and local rejection of unapproved
targets or missing Session secret. This is not CNG, Schannel, DPAPI, helper,
journal or assembled Runtime-client acceptance.

## Native protected-client checkpoint

- Windows build 10.0.26200.0, PowerShell 7.6.9, .NET 10.0.14, Python 3.15.1.
  The helper pins its three packaged source files and the native runtime/IPC
  version. Private configuration uses inherited pipes, not arguments or logs.
  The pinned [.NET ProtectedData implementation](https://github.com/dotnet/runtime/blob/v10.0.14/src/libraries/System.Security.Cryptography.ProtectedData/src/System/Security/Cryptography/ProtectedData.cs)
  uses the no-UI flag for current-user DPAPI.
- `pwsh -NoProfile -File tests/runtime_wire/journal.ps1 -JournalSource
  src/backend/infrastructure/adapters/windows/RuntimeJournal.cs` passed the
  synthetic DPAPI, stale revision, wrong-binding entropy, restart/readback,
  lock, hardlink and tamper checks. The named fixture was removed. The first
  compiler attempts lacked explicit ProtectedData, Claims, NonGeneric and Console
  references; the pinned launcher now supplies the exact installed references.
- With `LIGHTHOUSE_TEST_NATIVE_HELPER=1`, `build/dot-pass4-venv/Scripts/python.exe
  -W error::ResourceWarning -m unittest tests.test_windows_runtime_journal -v`
  passed concurrent **process** exclusion, durable restart, and the wrong-binding
  negative case. Initial test operations succeeded but its cleanup callback
  was synchronous and raised `no running event loop`; an async cleanup callback
  fixed it. The final command checked the generated directories were absent.
- `build/dot-pass4-venv/Scripts/python.exe -W error -m unittest
  tests.test_runtime_journal_codec -v`: three passed. Rejects ambiguous/corrupt
  typed records and preserves the original execution during unresolved replacement.
- Existing disposable WSL `Ubuntu-22.04` mirrored stack:
  `build/dot-pass4-venv/Scripts/python.exe -W error::ResourceWarning
  -m tests.runtime_wire.run --distribution Ubuntu-22.04
  --python-image lighthouse-dot69-restore-verifier:local --deps <fixture-deps>
  --native-helper`. The cold WSL path lookup first timed out at ten seconds
  before fixture creation. An isolated path/readiness check succeeded; rerun
  passed. PostgreSQL 17.12 and Caddy 2.11.9 used an unpublished DB/backend and
  IPv4 loopback-only Caddy. Native helper used non-exportable CNG and
  Schannel for one original, nonrenewing signed inspection; wrong trust
  root denied. Windows and Linux fixture clients recovered all four
  deliberately lost post-commit creation/replacement responses. Paired
  shutdown took 0.83 seconds; exact fixture leaves and three CNG keys,
  containers and temporary files were removed; firewall scope was unchanged.

This is custody/transport and legacy wire evidence, not the assembled
protected Runtime lifecycle. Journal-driven enrollment/Session recovery,
interruption tests, native observer, presence and remaining acceptance cases
remain pending. No actual Agent host, model or G2/G3 action ran.

## Journal-first Session sequencing checkpoint

`build/dot-pass4-venv/Scripts/python.exe -W error -m unittest
tests.test_runtime_client_sessions -v`: four synthetic I/O tests passed.
They assert the operation is saved before issuance, an uncertain signed write
is persisted before transmission, recovery leaves the original mutation count
unchanged, and a stale challenge or absent journal does not authorize a write.
Replacement waits for backend-confirmed Owner authority and preserves the old
execution until the exact replacement is confirmed. These are app-client state
tests, not actual Wire + Windows journal lifecycle acceptance. Bound Sessions
hold until the matching signed backend extension exists. Enrollment and
assembled Runtime custody/recovery remain pending.

Complete backend regression through implementation source
`04aa95415ce099756abffceee079863f958de747`: 366 discovered, 356 passed,
ten skips (nine separate external OpenBao cases and one Windows-only helper
case). The Windows-specific execution was run separately and passed above.
Fixture PostgreSQL 17.12 container and internal network were verified absent.


## Assembled legacy-client and bound-Session checkpoint

- Eight focused Windows synthetic codec/Session/enrollment tests passed with
  `-W error -m unittest tests.test_runtime_client_enrollment
  tests.test_runtime_client_sessions tests.test_runtime_journal_codec`.
  Enrollment journals the selected SPKI and stable operation before a
  server-assigned key UID exists. It retains the eventual key UID but never
  persists the Owner's one-use value. The successful-source checkpoint is
  `96e4f894a9ba1a22f7f323046ed9125f9f85a2a8`.
- Actual fixture command: use the earlier Windows/WSL disposable wire command
  with `--journaled-client` instead of `--native-helper`. The first attempt
  reached a deliberately withheld mutation response; recovery then tried to
  reuse a native wire channel which had correctly retired on ambiguous
  transport. The harness now independently verifies the operation committed,
  reopens the bounded wire and DPAPI journal helpers, and recovers only with
  a new signed read. The rerun passed Windows initial enrollment, exact
  post-commit creation/replacement DPAPI restart recoveries and preserved
  Original Session UID/fence/expiry. Linux conformance recovered both
  withheld responses, for four total. Paired backend shutdown 0.95 seconds;
  named Docker/TLS/CNG scopes cleaned, firewall unchanged. This was a
  controlled helper/journal restart, not a Machine sleep or G2 actual Agent test.
- `20261202_11` retains the exact signed integration on each newly bound
  Session operation and checks the same binding in the current projection.
  Existing Operations and Sessions remain unbound. Twenty-four focused
  legacy, PostgreSQL schema and upgrade checks passed; a separate actual PG
  test passed for wrong/missing issuance and signature echoes, exact
  successful binding and denial of rewriting the stored projection.
- Two pure A1 tests passed: the 600 rolling threshold releases only at the
  exact elapsed boundary, clock regression holds, and presence global/combined
  per-pair limits stay distinct. No A1 or capacity acceptance is claimed by
  these policy tests. Durable proof/window state and renewal are not wired yet.


## Durable A1 issuance checkpoint

- Full backend regression of signed-binding checkpoint
  `e92382dfa2d51f12da7974a0ceddf33a8da83f8a`: 370 found, 360 passed,
  nine external OpenBao skips and one separate Windows native helper skip.
  Disposable PostgreSQL cleanup verified.
- Migration `20261202_12` appends bounded per-Session descriptor slots,
  certificate/global rolling windows and a transient nonce cache. The
  cache has no UPDATE grant; it uses exact scoped insert/delete. The
  first real duplicate test failed because requesting a row UPDATE lock
  on this immutable table exceeded the restricted fixture role. That
  lookup now uses existing Registry serialization while charge/projection
  rows are locked. No INSERT/UPDATE history authorization was widened.
- Actual disposable PostgreSQL test now confirms simultaneous identical
  issuance returns exactly the same input echo, nonce, deadline and proof
  UID, and charges the two windows only once. Exact retry still works when
  both windows are full; changed content/new recovery fails; the original
  current lease does not move. Verification also checks raw nonce is
  absent from the descriptor. Schema comparison and populated upgrades
  pass. Twenty-six focused actual PostgreSQL 17.12 regressions passed; the
  disposable container and internal network were verified absent.
- Eight focused native Python domain/model tests passed. Signed heartbeat
  shape derives its sample only from the nested observation; unknown
  context generation cannot be supplied as a made-up UID or evidence
  object. The initial optional nonce model emitted a Pydantic repr warning;
  field-level repr metadata removed it without exposing the value.

The issuance service and signed models are unmounted. Signed settlement,
authoritative renewal, recovery closure, wiring, backup/cache exclusion and
capacity acceptance remain pending. Nothing here releases G2 or G3.


## Signed settlement and shared lease checkpoint

- Seven focused RFC 9421 signature and immutable request preparation tests
  passed with `-W error -m unittest tests.test_runtime_signatures
  tests.test_runtime_request_preparation`. The exact two additional signed
  paths are in the signature adapter. They are not mounted in ASGI or Caddy.
- Eight focused Session policy and protected client tests passed. Current
  eligibility and inspection use the current projection without rewriting
  the original Session receipt. Current inspection is separately exposed for
  bound Sessions; the legacy unbound wire shape is unchanged.
- Actual PostgreSQL 17.12 and RFC 9421 test exercised one signed heartbeat,
  original receipt recovery with no renewal, signed nonacceptance of a
  second intent, denial of the delayed original mutation, and exact
  ephemeral nonce removal. It checked that signed inspection returned the
  renewed deadline separately from the immutable original one. The
  observation/mode sink was synthetic, not actual native or database-backed
  observation acceptance. Complete focused PG suite (Session, schema
  equivalence and populated upgrade) passed 27 tests; isolated cleanup
  verified.
- Runtime Owner lease metadata now derives its current marker from the
  same projection and still reads no verifier values. Projection wiring
  is committed locally; no G2/G3 actions and no remote changes.

The actual observation/history sink, authoritative Owner participation
state, endpoint and Caddy wiring, client pulse, adapter, UI/restore and
full acceptance remain pending. There is no real heartbeat listener yet.

### Bound heartbeat, read-only observations, and participation checkpoint

- Baseline for this implementation checkpoint: local branch at
  `e8e889fe2bbb8d8b94fe917d722d4d36ef2312b7`, with approved
  documentation head `5efcc2191f69f788c45ad8a07d83be0587b2095a`.
- On KEVEN, the Windows Python 3.15.1 command
  `python -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps <disposable-fixture>/deps --journaled-client`
  completed a scoped enrollment and a lost signed heartbeat through real
  Caddy 2.11.9 and disposable PostgreSQL 17.12. The original Session receipt
  stayed immutable, the renewed lease was separately recoverable, and the
  signed write was not replayed. The Windows identity and certificates
  were synthetic. Paired shutdown took 0.94 seconds and the fixture
  removed disposable resources without changing firewall configuration.
- The complete backend discovery run at this checkpoint (before the two
  standalone capability policy tests were added) ran 378 tests in 98.720
  seconds: 367 passed and 11 skipped. The isolated Linux Python 3.15.1 /
  PostgreSQL 17.12 launcher command was
  `wsl -d Ubuntu-22.04 -- python3 <disposable-fixture>/pg-suite.py <disposable-fixture>/deps`.
  It confirmed the disposable container and network were absent on exit.
- The disposable PostgreSQL Session, schema and upgrade checks passed 29
  tests. Separate schema/upgrade and protected Owner HTTP checks verified
  participation version conflicts, fresh approval and denial of direct
  runtime-role writes. All fixture cleanup checks passed.
- On KEVEN, `LIGHTHOUSE_TEST_NATIVE_HELPER=1` and
  `python -W error -m unittest tests.test_windows_metadata_observer tests.test_windows_runtime_journal tests.test_runtime_connector tests.test_runtime_heartbeat_client -v`
  passed five tests (Python 3.15.1, PowerShell 7.6.9, .NET 10.0.14).
  The metadata adapter used a synthetic local AF_UNIX peer, refused an
  inbound request without sending a reply, and removed its fixture. No
  actual Agent context was discovered or operated.
- `python -m unittest tests.test_runtime_capability_policy -v` passed two
  policy tests for the fixed capability profiles. This does not verify
  durable declarations, independent evidence, Owner publication, or
  invalidation after restore.

Pending in G1: complete durable capability/evidence and Owner projections,
verify the native/UI and restore paths, and complete the uncovered
acceptance matrix including load. G2 and G3 remain closed; no live or
production behavior was authorized, exercised, or accepted.

### Durable capability schema and Owner publication checkpoint

- The isolated baseline of this checkpoint is
  `dc00e8697291d973d352db03044f1abc37e704e3`. Migration `20261203_15`
  establishes exact Agent/Runtime ownership, immutable revisions, and
  append-only acceptance/withdrawal storage. The runtime role has no direct
  write privileges on these tables. Owner-origin publication uses the claimed
  exact body, rechecks current authority under locks, uses a revision CAS and
  commits the Owner audit with the revision. This service has not yet been
  exposed as a native action. Source-prefilled declarations remain closed
  until their observation provenance is verified by the service.
- Windows Python 3.15.1: `python -m unittest tests.test_runtime_capability_models tests.test_runtime_capability_policy -v` passed four tests. The original import failed because Pydantic does not combine a strict field constraint with a literal; a strict integer with exact bounds fixed it.
- The first disposable PostgreSQL 17.12 schema run reported 20 passes and
  one error: the application metadata placed an existing implicit-schema FK
  target in the explicit public schema. Correcting only the app metadata's
  reference spelling restored schema equivalence. The 39-test persistence
  and Registry run then passed (before adding the publication scenario).
- Initial publication failed closed because a qualified SQL local variable
  was interpreted as a table reference. Renaming locals/arguments fixed that
  error; the rerun passed both the publication/audit test and schema parity.
  Exact selector suffix for the disposable launcher:
  `tests.test_registry_postgres.RegistryPostgresTests.test_capability_publication_is_scope_bound_audited_and_compare_and_set tests.test_postgres_persistence.PostgresPersistenceTests.test_native_uuid_and_named_constraints_match_alembic_metadata`.
  All attempts reported the disposable container and network absent on exit.
- Acceptance/withdrawal application wiring, Owner/native views, restore,
  and matrix/load verification remain pending. G2/G3 stayed closed.

#### Owner HTTPS publication transport

- Mounted only the exact Agent/Runtime Owner publication routes and the
  nonrenewing read-only operation receipt on the HTTPS Owner app. Manifest
  publication gets the 32 KiB limit; unrelated routes retain their bounds.
  Canonical public documents hash compact sorted UTF-8 JSON. No native broker
  action or browser route is enabled by this source change alone.
- Initial HTTP assertion expected 401 for a consumed grant; the existing
  Owner fence correctly returned the explicit held status 409. With the
  assertion corrected and receipt added, the two focused disposable PG tests
  passed: exact grant, cross-route denial, consumed-grant hold, no-store
  receipt, direct writes denied, and cleanup verified. Selector suffix:
  `tests.test_registry_postgres.RegistryPostgresTests.test_capability_publication_native_owner_route_never_discovers_an_agent tests.test_registry_postgres.RegistryPostgresTests.test_capability_publication_is_scope_bound_audited_and_compare_and_set`.

### Capability evidence chain, Owner visibility and cache exclusion

- Baseline `0d680143bd9297df7aef150ca48d3cb7bf06bd5c`. Migration
  `20261203_16` makes evidence acceptance and withdrawal exact Owner writes.
  It locks the manifest, rechecks current epoch and grants, compares the
  latest exact criterion/scope and refuses an older/reused run. The audit
  and typed operation receipt commit with the result; withdrawal has no
  outcome or tested-at time. Active Agent demonstrations are not admitted.
- Isolated Linux/Python 3.15.1/PostgreSQL 17.12: the synthetic evidence
  acceptance/failure/withdrawal test passed, including historical labels
  and a scoped cursor. The combined disposable launcher with
  `tests.test_owner_restore_postgres tests.test_registry_postgres tests.test_postgres_persistence`
  ran 44 tests, all passing (38.502 seconds). A real custom dump/restore
  omitted seeded presence cache data while preserving its schema and the
  durable Session projection. The runbook now specifies this exact data-only
  exclusion; no deployed backup command was run or changed.
- Owner-only metadata reads share the same exact trust and lease projection.
  They show independent sample freshness, last accepted heartbeat, bounded
  observation history and integration history. The intermediate focused
  test failed due to a test-only missing UUID import; using its existing
  native Runtime identity corrected it. The final three-test disposable
  run passed the current-lease projection, actual signed synthetic heartbeat
  with connected/stale/expired cases, and the Owner participation route with
  empty historical views. Fixture container and network absence verified.
- Pending: exact evidence factor reconstruction for nonstructural current
  applicability (these remain inconclusive), source-prefill provenance,
  desktop typed confirmation and presentation, protected trust inventory v2
  and high-water reconciliation, plus uncovered G1 acceptance/load. The
  archive canary is not a claim of completed Pass 4 recovery. G2/G3 held.

### Packaged Registry read-only surface

- Baseline `dc63fae3a9fc20d3f656341934788759c12f078a`. Added typed native
  reads for exact Runtime presence/mode/integration, archived observations,
  declaration/revision/evidence and public receipt targets. Only four exact
  native GET routes accept one canonical UUID cursor, never a write, host,
  redirect, encoded alternate or additional query. Renderer does not use HTTP.
- Agent and Runtime detail now display separate scoped claims/evidence; Runtime
  shows the independent connection, context, operation, connector and Owner
  participation dimensions. The frontend uses a conservative monotonic clock
  from the original request start to expire each sample and the Server lease.
  It does not display a cached connected state past that bound without refresh.
- Offline KEVEN `cargo test --offline --locked` (Cargo 1.93.0), 23 passed.
  `npm.cmd run build` and `npm.cmd test` (Node 24.13.0, Vite 8.4.0,
  Vitest 5.1.2), build and 175 tests passed. New fakes check independent expiry
  and disconnected/draining rendering. No desktop ceremonies were invoked.
- Typed Owner mutations/uncertain-write reconciliation UI, recovery inventory
  v2/high-water, source-prefill/current applicability and uncovered acceptance
  remain pending. G2/G3 remain held.

### Native Owner confirmation and operation reconciliation

- Baseline `f3c24622562e61ed18f5463e9826a82fb52a7997`. Finite desktop actions
  carry the exact subject and compare-and-set counter/revision. Manifest
  confirmation shows the digest computed from the document sent to the
  backend; verification confirms claim, criterion, result, evidence and
  factors digest. The native broker returns the public operation UID when
  the already-authorized send ends unconfirmed; the form holds additional
  submissions and can query the exact receipt or matching participation
  operation. This is not an automatic retry.
- KEVEN `cargo test --offline --locked`: 24 passed. An initial new test's
  incorrect expected digest failed; Python and Rust independently showed
  `b9f83700c2b9b83fbe7a48601abcfc11010e944904425c5c1789c3ea45be3c38`
  for the same empty version-one fixture, and the corrected test passed.
  A counter above JavaScript's exact integer range remains exact natively.
- `npm.cmd run build` passed on Node 24.13.0 and Vite 8.4.0.
  Final `npm.cmd run typecheck` and `npm.cmd test` passed (176 tests).
  The renderer fake confirmed no second mutation while the first result
  was uncertain and only a scoped read on check. Windows Hello, UAC and
  actual Agent activity were not used. Remaining: integration binding UX,
  source-prefill/current applicability, protected recovery v2/high-water,
  and uncovered acceptance and load.

### Protected public inventory v2 boundary

- Baseline `7c6c3ca75900b5434d92ae0b92b40a290999b345`. Source capture and
  native private operator now use required version 2. Public summaries
  carry versioned Runtime participation, current manifest identity/digest/
  high-water, and latest exact verification IDs/digests. The common 4 MiB
  and 16,384-entry limits include all summaries; no report bodies, nonce,
  credentials, or proof hashes are exported. Version 1 is rejected.
- KEVEN `cargo test --offline --locked --features owner-operator` passed
  15 private operator and 24 desktop unit tests (no platform ceremony).
  The first PostgreSQL command included an invalid test module selector;
  both restore tests ran successfully, but the command failed overall.
  Correct selector `tests.test_owner_restore_postgres tests.test_registry_postgres.RegistryPostgresTests.test_capability_verification_preserves_history_and_refuses_old_pass_after_failure`
  passed all three tests on disposable PostgreSQL 17.12, including actual
  restore/current capture and nonempty capability result digest. Cleanup
  confirmed after both attempts.
- Captured nontrivial Pass 4 state is held closed pending the durable
  reconciliation change. No real recovery or live provisioning ran. G2/G3 held.

### Protected Pass 4 recovery application

- Baseline `0ec114d281f0bb846235ec5069d32b15b0b519f3`. Added isolated
  migration `20261203_17`. The operator transaction keeps participation
  provenance, retires prior leases and integration bindings, redacts
  execution verifiers, removes transient proof rows, and keeps known
  manifest/result gaps in the immutable recovery receipt. Ambiguous modes
  stay Draining. Restored publication consumes the next ordinal above the
  independently captured high-water, not the last ordinal in the backup.
- The real disposable PostgreSQL 17.12 custom dump/restore fixture created
  a capability revision, verification, and Draining transition after the
  historical backup. Recovery preserved Draining, retained exact missing
  revision/result identities in its receipt, and did not reconstruct either
  missing record. Fresh reconfirmation used the original aggregate identity,
  a fresh revision UID and the next higher ordinal. No-restore and the
  existing first-request/restart trust retirement checks also passed.
- The first expanded fixture exhausted the existing eight fresh grants per
  Session and correctly got 401. The fixture now uses another signed-in
  synthetic Session; no grant limit was changed. Initial backend discovery
  ran 387 tests and recorded five errors and one failure: three empty
  downgrade fixtures hit the overly broad downgrade hold; two repository
  recovery fixtures lacked v2 summaries/reserved synthetic assertions; the
  duplicate-member fixture still searched for version 1. The hold now guards
  only populated recovery evidence and fixtures target version 2.
- Final full disposable launcher `wsl -d Ubuntu-22.04 -- python3 <disposable-fixture>/pg-suite.py <disposable-fixture>/deps`
  ran 387 tests (376 passed, 11 skipped) in 105.877 seconds, with the
  container/network teardown verified. Offline KEVEN `cargo test --offline --locked --features owner-operator`
  passed 15 private-operator and 24 desktop tests; four focused Python
  trust inventory and recovery plan tests passed.
- Pending G1: exact source proposal attribution/current-factor projection,
  native integration binding/reconciliation and remaining acceptance/load
  coverage. No live operation, production material, Hello/UAC, or G2/G3.

### Exact prefill, applicability, and native integration binding

- Baseline `57b7855da583dc32789796edbb21fc45274a7fe4`. Current signed
  proposal prefills carry the exact sample/subject, source, version and
  digest. Fresh Owner publication compares the draft against the current
  eligible signed sample; refreshed heartbeat traffic cannot re-age the
  underlying context proposal. D5 compares known binding and exact current
  Session factors while leaving unknown build, environment or generation
  factors unverified. Historical and latest results remain distinguishable.
- Native integration binding displays the exact Runtime, prior binding,
  environment, public context and digests before fresh approval. The
  operation receipt is read-only and scoped to the original operation UID.
  Initial disposable receipt comparison failed on inconsistent date-time
  spelling in GET versus POST, not on identity; both now use the same view.
- Three focused tests passed on PostgreSQL 17.12 in 3.439 seconds with
  cleanup: integration receipt plus mode CAS, signed-transport publication
  source/factor projection, and verification failure/withdrawal history.
  KEVEN offline Cargo and renderer checks passed: 24 Rust tests, production
  frontend build and 176 frontend tests. No Hello, UAC, Agent or live run.
- Complete S13 load and remaining matrix acceptance are not yet established.

### Real transport capacity driver and initial smoke

- Baseline `499a2fa50904bb629caffc8fe594c60979ad80a2`. The optional fixture
  command intentionally pre-warms distinct synthetic Sessions without
  raising or using the legacy enrollment allowance. It sends real TLS and
  RFC signatures through the actual disposable Caddy/PG pair. It measures
  committed 60-second renewals, verifies signed recovery of half the
  originals, overlaps legacy inspection, and verifies live, cache and
  admission counts. No configured provider or real Agent is involved.
- Initial WSL path translation timed out before any fixture provisioning;
  read-only WSL readiness confirmed mirrored mode, and the unchanged smoke
  then completed. Exact command:
  `python -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps <fixture>/deps --capacity 1 --capacity-seconds 10`.
  PostgreSQL 17.12, Caddy 2.11.9, one shared-certificate Runtime, one signed
  heartbeat/recovery and one legacy inspection. p99/max 0.234 seconds,
  one healthy lease, zero pending proofs, issuance high-water two, one
  observation. Pair SIGTERM 0.89 seconds; fixture Docker resources, TLS
  files, and all scoped CNG keys removed; firewall scope unchanged.
- The all-shared `--capacity 100 --capacity-seconds 900` attempt (same
  command, checkout `d31b6d1ecc4ea814117a071171538a45ffe1bd5c`) failed:
  a challenge read raised Windows socket error 10053 and backend shutdown
  reported container exit 255. Fixture leaves and CNG keys were absent,
  firewall scope was unchanged, and follow-up read-only Docker listings
  showed no `lhwire-` containers or networks. No capacity results were
  recorded. At 01:24:47 UTC, read-only WSL uptime was 34.58 seconds
  (boot circa 01:24:13 UTC, in the expected run interval). This supports
  interruption by WSL shutdown/restart; it does not prove why WSL stopped
  or whether the fixture would have passed on a stable boot. Capacity now
  uses a bounded foreground WSL process and checks boot continuity; on a
  failed request it also reports the first failed round and elapsed time.
  No WSL settings or installed services were changed. Full S13 and
  G2/G3 acceptance remain pending.

- With the bounded WSL hold at `2df5202ab57f0f019619c664024a4cfc8cea27ac`,
  the original topology passed `--capacity 25 --capacity-seconds 60` using
  the same prefix above. 100 heartbeats, 50 signed recoveries, four legacy
  inspections, 25 unexpired leases, zero pending proofs, issuance high-water
  150, and 25 observations; 60.075 seconds elapsed, p99 1.1551 seconds,
  maximum 1.1867 seconds. Pair shutdown 0.90 seconds; fixture cleanup and
  unchanged firewall passed. This short test does not prove the 15-minute target.
- Separately registered synthetic leaves and deterministic phased starts
  passed `--capacity 5 --capacity-seconds 10 --capacity-certificates separate
  --capacity-starts phased` on the five changed fixture files in this commit.
  PostgreSQL 17.12, Caddy 2.11.9, five signed heartbeats, three recoveries
  (the first half rounded up), one legacy inspection, five healthy leases,
  zero pending proofs, issuance high-water eight, five observations, and
  zero observed lock waiters in one snapshot. Elapsed 10.076 seconds,
  p99/max 0.2185 seconds; pair SIGTERM 0.87 seconds; cleanup and firewall
  comparisons passed. One snapshot is not proof of no contention.

- At `3356f9f4bd4d95bd955965c909f2659d3aa49cfd`, the 100-Runtime
  synchronized shared-certificate run stopped at round 7 after 91.350 s:
  the challenge POST returned HTTP 429. WSL boot was unchanged, actual
  SIGTERM took 0.94 s, and fixture cleanup/firewall checks passed. This
  replaced the prior VM interruption with an observed application denial.
  The challenge endpoint maps the dedicated issuance window and open-proof
  bounds to the same 429; the response does not independently distinguish
  them. With one outstanding presence proof per synthetic Runtime and one
  legacy inspection, the 400/4 open bounds were not reached by the workload
  absent lingering proofs. Four nominal rounds of 150 issues equal all
  600 slots, so arrival jitter at a rolling boundary can deny a request.
  The fixture now retries only the exact unchanged issuance descriptor
  after the typed 429. It never retries a signed write or changes budgets,
  Session leases, or the nominal 15-second cadence. It counts denials and
  measures from the first issue request, including any retry delay.
  Final S13 acceptance remains pending.

- At `dfbf8780d16c407de06ab79cd49ddc91f76d8d3e`, the same 100-Runtime
  synchronized shared-certificate case with bounded exact-issuance retry
  completed eight rounds, then stopped at 127.519 seconds in round nine.
  The fixture observed 231 typed issuance 429s before a parent challenge
  response timed out; no complete p99 or 15-minute acceptance result.
  WSL boot was unchanged, paired SIGTERM took 0.98 seconds, and cleanup
  removed the three exact CNG keys, TLS leaves, and scoped Docker
  resources with unchanged firewall scope. The repeated typed denials
  rule out the earlier WSL interruption as the explanation for this run.
  Retry adds work in an already busy window; this result alone does not
  isolate the source of the final timeout. Production limits and the
  15-second nominal cadence are unchanged. Compare phased arrivals at
  the same nominal load; do not treat a phased pass as synchronized
  acceptance.

### Historical Busy Session and original operation cutoff (S03)

- PostgreSQL 17.12 / Python 3.15.1 disposable suite: two tests passed in
  1.714 seconds; exact selectors in `tests.test_runtime_sessions_postgres`
  were `RuntimeSessionPostgresTests.test_busy_historical_session_renews_after_original_receipt_cutoff`
  and `RuntimeSessionPostgresTests.test_signed_presence_renewal_and_recovery_close_without_replay`.
  The privileged fixture seeded a 25-hour-old original receipt and a
  separate still-current lease, then restored the immutable-history checks
  before running through the actual restricted-role HTTP/signature/service
  path. The original operation recovery returned 410; exact Session
  inspection and signed Busy heartbeat used the current lease and preserved
  the old receipt. Signed recovery returned or closed the same intent
  without renewal. Fixture PostgreSQL container and bridge verified absent.
  This is historical synthetic evidence, not a 25-hour live or real Agent run.

### Capacity matrix follow-up and Connector admission handling

- At `296293bc684ca1aa8cdb8f9ba051796aba53f364`, ran the same
  `tests.runtime_wire.run` command above with explicit
  `--capacity-certificates` and `--capacity-starts`:
  - 10 separate/synchronized / 60 s: 40 heartbeats, 20 recoveries,
    four legacy inspections, 10 healthy, zero pending, high-water 60,
    zero 429s, p99 and max 0.5501 s.
  - 50 shared/phased / 60 s: 200 heartbeats, 100 recoveries,
    four legacy inspections, 50 healthy, zero pending, high-water 300,
    zero 429s, p99 0.1421 s, max 0.1799 s.
  - 100 separate/phased / 60 s: 400 heartbeats, 200 recoveries,
    four legacy inspections, 100 healthy, zero pending, high-water 600,
    zero 429s, p99 0.1579 s, max 0.2003 s.
  - 100 shared/phased / 900 s requested: five rounds completed; failed
    on typed presence issuance admission after 111 rate-limit responses
    in round 6 at 80.444 s. No 15-minute or p99 result. Same server
    budgets and nominal interval; phase offsets span 7.5 seconds.
- The three completed cells each had four lock snapshots with no observed
  waiters, not proof of no lock contention. All four cells ran actual
  PostgreSQL 17.12 and Caddy 2.11.9; actual pair SIGTERM took 0.89/0.95/
  0.88/0.92 s respectively. Scoped CNG/leaf, Docker and firewall cleanup
  verified; follow-up scoped names absent after the failed cell.
- Source review found a separate client defect: an exact presence-rate
  denial was treated as a fatal protocol failure. The presence-only
  mapper now keeps it transient with the previous transport and journal.
  No generic 429 relaxation, immediate replay, automatic lease extension,
  legacy behavior change, or admission change. Five targeted Windows
  Python tests passed with the synthetic heartbeat/Connector command
  `python -B -m unittest tests.test_runtime_heartbeat_client tests.test_runtime_connector -v`.
  This does not resolve the measured 100/shared capacity shortfall.

- Full disposable backend discovery at `c94777f61b815dc208dc8c1d22eb1b4825274563`
  ran 390 tests in 110.670 seconds (379 passed, 11 skipped); the isolated
  PostgreSQL container and bridge were verified absent. Same synthetic
  PostgreSQL 17.12/Python 3.15.1 launcher as the previous full discovery.
  Externally configured vault and native-only skips remain explicit.
- The next capacity comparison keeps the 15-second nominal cadence
  and identical DB admission. For phased cells of at least one minute,
  it spreads first sends over a full 15-second phase and can reuse one
  verified TLS connection per synthetic Runtime. The overlapping
  legacy request uses an independent connection. No signed replay or
  weakening of validation; the harness reports reused connections to
  distinguish a genuine reuse comparison from repeated TLS handshakes.

### S13 shared-certificate capacity remains open

- At `bf91ceea8585c0daeb6c0e3eee054cadd5014982` the comparison used
  `--capacity 100 --capacity-seconds 900 --capacity-certificates shared
  --capacity-starts phased --capacity-reuse-tls`. Cold WSL path startup
  first timed out before provisioning. Read-only WSL readiness returned
  mirrored mode, then the actual disposable comparison ran.
- Five rounds completed. In round six at 89.520 seconds a recovery-child
  issuance exhausted its bounded retries after a cumulative 74 typed
  429s. A completed p99 and final connection-reuse count were not
  emitted. The setup used the same PostgreSQL 17.12 and Caddy 2.11.9.
  WSL boot was unchanged, actual paired SIGTERM took 0.95 seconds,
  exact CNG keys/leaves were removed, firewall comparison passed, and
  scoped Docker containers and bridges were verified absent.
- This is an S13 shortfall under the unchanged approved limit and interval,
  not a reason to silently change either, accept the one-minute separate
  result in its place, or claim full G1 readiness. At the requested pace
  the nominal load equals 600 issues per minute, leaving no margin for
  arrival variation inside a rolling window. Sizing/serialization review
  is needed before changing the binding profile; no G2/G3 work was done.

### Presence expiration across an actual Registry lock wait

- PostgreSQL 17.12 disposable selector
  `tests.test_runtime_sessions_postgres.RuntimeSessionPostgresTests.test_presence_expiration_is_rechecked_after_real_registry_lock_wait`
  passed in 3.854 seconds. The fixture observed a real pending advisory
  lock while the Session lease was still valid. After PostgreSQL's own
  clock crossed expiry and the blocker released, signed settlement and
  subsequent recovery issuance denied; lease, sequence, closed intent
  and audit count were unchanged, and no observation was recorded.
  Temporary PostgreSQL container and network were verified absent.

### Current Windows journal/TLS regression

- At `48bc02ca85971ce73c8088fa7addf7931d265d84`, ran
  `python -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps <fixture>/deps --journaled-client`
  with mirrored WSL, PostgreSQL 17.12 and Caddy 2.11.9. The backend and
  database had no published ports. Windows verified protected binding
  and renewal using three distinct non-exportable user-scoped P-256
  software keys. Four committed Session replies were withheld and
  recovered across the two fixture clients; the Windows client also
  recovered one signed heartbeat. Linux is protocol-only evidence.
  Real paired SIGTERM finished in 0.92 s. Exact fixture keys, TLS
  files, containers and networks were removed; firewall unchanged.
  No real provider, model, production enrollment or live operations.


### Lead-reviewed 120-second diagnostic

- Reviewed Codex's bounded diagnostic plan on Issue #75. At
  `b2fe9fc0f3c74c5833f0f52f7d50a381b4507fda`, three focused fixture tests
  confirmed exact unchanged issuance can succeed past the old five-attempt
  cutoff, still has fixed backoff/deadline/attempt bounds, and can drive
  an independent next tick while another Runtime waits. Two existing
  admission tests also passed. No cadence, budget, grace or workload
  change.
- Exact fixture arguments:
  `--capacity 100 --capacity-seconds 120 --capacity-certificates shared
  --capacity-starts phased --capacity-reuse-tls --capacity-diagnostic`.
  It stopped at the first unexpected failure, challenge HTTP 503 on
  Runtime lane 35's first parent attempt at 5.326 seconds. Partial:
  35 heartbeats, 18 recoveries, one legacy inspection, 71 requests on
  reused TLS, high-water 53, zero 429s, 100 healthy at snapshot, zero
  pending, partial p99/max 0.1633 seconds. Those are explicitly not
  measurements at the target rolling boundary. The response subclass was
  not captured, so the cause is not established. Failure occurred before
  the limit or the first 60-second boundary, and there is no basis to
  ascribe this run's 503 to the earlier 429s.
- Actual pair SIGTERM 0.87 seconds; fixture TLS/CNG and Docker resources
  removed, firewall unchanged. No 15-minute retry or matched
  boundary-crossing control was attempted after this early failure.
  The fixture now distinguishes the exact known public service codes and
  edge fallback from unclassified 503 without printing content. The
  source/edge/storage diagnostic remains open; no product change or
  capacity acceptance is inferred.
### Owner-approved 750/minute trial candidate

- [Codex's independent 600-profile run](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7382311582)
  at 8bf61bd first observed the global window full at request 601, with no
  open proofs and 2.131 seconds to oldest expiry. It stopped at 93.851
  seconds with 208 issuance denials. That establishes the first sampled
  bottleneck, not the cause of every later failure or the earlier 503.
- [Craig's recorded trial approval](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7382585523)
  permits only the G1 candidate: 750 rolling issuance charges at both
  global and certificate scopes. Migration 20261203_18 replaces only the
  storage cardinality constraint and never resets timestamps. All
  other limits, workload and acceptance criteria remain unchanged.
- The historic approved design remains at 600. This trial is not a
  permanent profile decision. The 120-second diagnostic and conditional
  15-minute acceptance, the unexplained early 503, independent review
  and G2/G3 acceptance are pending.
- Windows Python 3.15.1: `python -m unittest tests.test_runtime_presence_admission
  tests.test_runtime_wire_capacity tests.test_runtime_wire_capacity_diagnostics -v`
  passed all seven tests. The initial fault-fixture test failed because its
  synthetic error passed an unsupported constructor argument. The fixture
  now instantiates the real type and attaches a test-only note to verify
  that even annotated failures are not echoed.
- Disposable PostgreSQL: existing `pg-suite.py` with selectors
  `tests.test_runtime_sessions_postgres.RuntimeSessionPostgresTests.test_presence_issuance_exact_retry_costs_no_charge_at_capacity`
  and `tests.test_registry_postgres.RegistryUpgradeTests`: three passed.
  Both fixture container and network were verified absent. Checks include
  reopening a transaction, preservation across migration, the 750/751 SQL
  boundary, exact retry, and rollback of the global charge on certificate
  exhaustion. A full database/process restart trial remains separate.

#### First 750/minute diagnostic: not a pass

- Checked source: `f84d7dd12934c2b4b1c48cc147592385f69b6932`.
  KEVEN Windows Python 3.15.1, mirrored Ubuntu-22.04 WSL, PostgreSQL
  17.12, and the pinned disposable Caddy 2.11.9 fixture. Command:
  `python -W error::ResourceWarning -m tests.runtime_wire.run
  --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local
  --deps <existing synthetic fixture deps> --capacity 100 --capacity-seconds 120
  --capacity-certificates shared --capacity-starts phased --capacity-reuse-tls
  --capacity-diagnostic`. The first CLI invocation included mutually
  exclusive `--journaled-client` and exited during argument validation.
  It provisioned nothing and is not a measurement.
- Actual measurement stopped at 120.017 seconds. All 800 signed
  heartbeats returned, 399/400 signed recoveries returned, eight legacy
  inspections completed, there were zero issuance 429s, peak issuance
  window 623, 2,300 successful replies on reused TLS, 100 current and
  zero pending proofs at snapshot. Observed heartbeat reply p99/max:
  0.1059/0.1753 seconds; these partial metrics are not acceptance.
- First failure: lane 99, single signed recovery response read,
  `TimeoutError` at 120.0118 seconds. The scheduler starts its final
  tick at 7 x 15 + 99 x 15/100 = 119.85 seconds and the diagnostic clamps
  every request timeout to the remaining cell time. That gives this
  entire heartbeat/recovery pipeline at most 150 ms, before scheduling
  delay. The timeout coincides with the fixture's capped deadline; the
  final recovery response and the earlier independent 503 remain
  unconfirmed. No generic or signed replay was attempted. Do not
  interpret zero 429s as a passing S13 run.
- Actual paired SIGTERM 0.83 seconds, all named leaves and three CNG
  keys absent, Windows firewall/source scope unchanged. Independent
  WSL Docker and Windows checks found zero fixture containers, networks
  and listeners on the exact test port. The separate Windows Docker
  Desktop endpoint was unavailable; it is not the fixture engine.
- No repeat or 900-second acceptance run: the approval requires a
  passing short diagnostic and cleanup first. Seek review of the
  finite cell cutoff before another measurement. No production change.

#### Corrected test-only cutoff

[Lead review](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7383114843)
and [recorded Owner authorization](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7383213659):
the 120/900 seconds bound starts, not completion of already-started
pipelines. No new starts at or after cutoff; a missed scheduled tick fails.
The fixture reserves at most 20 seconds for final in-flight work,
cancellation and bounded joins, then at most 60 seconds for exact
teardown and positive verification. The +5/+9 issuance deadlines,
8-second socket ceiling, deterministic recovery selection, 750 trial
limits, workload and acceptance criteria are unchanged. No signed
replay or generic 503 retry. Python 3.15.1 focused verification:
13 passed, including a fake pipeline from 119.85 to 120.05 s, exact
cutoff rejection, expired stage budget, socket cancellation ownership,
drain overrun, cause propagation and unconfirmed cleanup.

#### Corrected 120-second trial: stopped on admission hold

- Exact candidate: 628951dc831075f589d63da3fd0f052d899fe917.
  One authorized repeat with the same exact command and environment as
  the first 750 trial: Python 3.15.1, PostgreSQL 17.12, pinned Caddy
  2.11.9, KEVEN/Ubuntu-22.04 mirrored WSL, 100 shared-certificate
  synthetic Runtimes, full 15-second phase, TLS reuse and diagnostics.
- First failure: recovery issuance on lane 67, request 252, intent 2,
  recovery 1, first attempt, at 25.2006 s. The server recorded
  admission held after open-counts and before completing a window
  charge; the known public error maps to HTTP 503
  presence_admission_unavailable. Open proof counts 0/0/0, database
  sample 1796312295.296174, Registry wait 0.199 ms, handler 10.581 ms.
  The persisted window validity reason and timestamp comparison were
  not sampled. The domain checks can hold invalid persisted windows or
  time regression; no exact cause or link to the prior early 503 is
  proven. The 750 threshold and final-pulse cutoff were not reached.
- Partial, 25.21 s: 168 heartbeats, 83 recoveries, two legacy
  inspections, zero 429s, rolling high-water 251, 403 reused-TLS
  requests, 100 healthy, zero pending proofs, no unfinished lanes.
  Completed-heartbeat p99/max 0.1147/0.1706 s do not establish acceptance.
- Paired SIGTERM 0.86 s, all exact leaves and three CNG keys verified
  absent. The harness marked cleanup unconfirmed because its single
  loopback-refusal check did not positively establish listener absence,
  and that exception skipped the final firewall comparison. Follow-up
  listings found no named fixture containers, networks or listener.
  Do not report this as an in-bound pass or claim a matched firewall
  digest. No host configuration change was attempted.
- No additional short run, long run, live activity or merge. Proposed
  follow-up: report sanitized window validity booleans and bounded
  PostgreSQL time deltas under controlled faults without changing any
  admission rule; independently verify listener and firewall with
  bounded teardown checks so one failed probe does not suppress others.

#### Offline guard witness and independent teardown checks

- [Lead's offline review](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7383723538)
  authorized no new capacity cell. The disposable diagnostic now records
  the actual failing scope and persisted construction versus the
  charge call. It uses the same already-read values for bounded count,
  type/timezone/order flags and signed time delta (clipped at 60 s).
  It emits only a bounded first/recent witness and re-raises the
  original hold. No extra SQL for a held or failed transaction and no
  production admission, security, limit, expiry or retry change.
- Python 3.15.1: `python -W error::ResourceWarning -m unittest
  tests.test_runtime_presence_admission tests.test_runtime_wire_capacity
  tests.test_runtime_wire_capacity_diagnostics tests.test_runtime_wire_cleanup`
  passed 21 tests. The first local invocation found an invalid
  line-continuation escape in the new cleanup test source; corrected
  it before the successful run. Controlled cases exercise the actual
  charge guard with a one-microsecond negative delta, unordered/naive
  windows and 751 timestamps, no additional query or write, and
  correlation in the capped recent ring.
- One actual disposable PostgreSQL regression via `pg-suite.py` and
  `tests.test_runtime_sessions_postgres.RuntimeSessionPostgresTests.test_presence_issuance_exact_retry_costs_no_charge_at_capacity`
  passed (0.887 s). A deliberately future certificate charge produced
  a hold and rolled back the tentative global charge; both persisted
  arrays and proof count matched their before-values. Cleanup verified
  the disposable PostgreSQL container and network were absent.
- Teardown now records independent Docker, Windows/WSL listener, probe,
  firewall, key/leaf, hold-process and workspace outcomes within the
  same budget. Controlled failures prove malformed/failed inventories
  are not empty inventories, an indeterminate probe cannot hide the
  firewall comparison, a missing or changed digest is explicit, the
  exhausted budget marks later checks unconfirmed, and the primary
  measurement error is retained even if teardown also fails.
- No in-memory digest from the original corrected run was retained.
  The original cleanup remains unconfirmed in-bound; later resource
  absence is unchanged. No cause assigned to either 503. No capacity
  rerun, 15-minute run, live operations or acceptance.

### S13 fresh reviewed short diagnostic: global window clock guard held

- Authority: Issue #75 comment 7384219326; exact candidate `a063175f0472d7a0d20565ed9f0dc66214d28e8a`; one attempt consumed. KEVEN Windows build 26200, Python 3.15.1, mirrored Ubuntu-22.04 WSL2 kernel 6.6.87.2; Docker 29.0.0, pinned Caddy 2.11.9, PostgreSQL 17.12.
- Command (local disposable dependency path represented by `$d`): `build/dot-pass4-venv/Scripts/python.exe -B -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps $d --capacity 100 --capacity-certificates shared --capacity-starts phased --capacity-reuse-tls --capacity-diagnostic --capacity-seconds 120`.
- Exit 1. First failure at 35.7747 s (lane 38, parent issuance, first attempt), HTTP 503 `presence_admission_unavailable`. Correlated server request 358 held at global `window_charge`: count 357, valid timestamp types/timezones/order, `now_minus_last_ms = -4257.072` unclipped, no open proofs, 0.246 ms registry wait, 10.468 ms handler time. The sampled PostgreSQL time was behind the latest recorded charge; this identifies the guard that held, not why the sampled time regressed or whether either historical 503 had the same cause.
- Partial at 35.784 s: 238 heartbeats, 119 recoveries, three legacy inspections, 615 requests on reused TLS, issuance high-water 357, zero 429s, 100 healthy, zero pending/unfinished. Completed-heartbeat p99 0.1143 s, max 0.1695 s; not acceptance.
- Exact cleanup confirmed: fixture stopped, paired SIGTERM 1.03 s; fixture containers/networks, Windows and WSL listener on port 59865, and TLS workspace absent; exact CNG keys/leaves clean, scoped hold process verified, same-run firewall digest matched. Supplemental loopback probe indeterminate. No 15-minute run, policy change, time/WSL adjustment, production operation, or G2/G3 acceptance.

### S13 post-resync 120-second invocation stopped during setup

- Authority: Issue #75 release comment 7385822927. Verified clean `14e87b545ca6276419d219699bac8a010ed1664d`; only this evidence document differs from reviewed code `a063175f0472d7a0d20565ed9f0dc66214d28e8a`.
- KEVEN, Windows build 26200, Python 3.15.1. Command (with `$d` the existing disposable dependency directory): `build/dot-pass4-venv/Scripts/python.exe -B -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps $d --capacity 100 --capacity-certificates shared --capacity-starts phased --capacity-reuse-tls --capacity-diagnostic --capacity-seconds 120`. Target fixture images were pinned Caddy 2.11.9 and PostgreSQL 17; no fixture servers started to report running versions.
- Exit 1: the initial `wsl -d Ubuntu-22.04 -- wslpath -a` translation of the existing dependency directory exceeded its 10-second subprocess timeout in the `Stack` constructor. First unexpected result; no retry. This preceded the fixture hold, network/listener/container creation, Windows CNG/certificate setup, and all measured work. No capacity metrics, no application/clock result, and no 900-second run.
- Setup cleanup: resource scope closed; the exact temporary workspace was removed and the same-run firewall digest matched. Container, listener and Windows key checks were not invoked because the stack never finished construction and those resources were never allocated by this invocation. No host/WSL setting changes, production activity, or application changes.

### S13 fixture-only WSL readiness ordering follow-up (offline)

The post-resync setup failure above remains a failed invocation, not a capacity result. Lead observed a different valid dependency path take 13.318419 s on its first WSL call and 0.292487 s warm. That does not establish the cause of the earlier timeout or the delay of the exact failing path.

Capacity stack construction now performs no WSL calls. The driver owns the existing bounded hold before one boot-ID readiness command, checks the hold before and after the read, then translates dependencies, fixture workspace, checkout and source. Initial readiness is capped at the lesser of 30 s and the remaining original 120 s setup budget. Path translation and the later boot-ID check retain the 10 s local ceiling and obey the applicable remaining budget. Readiness/translation failures retain the original exception with a stage note, prevent fixture allocation, and still attempt independent hold, firewall and workspace cleanup; unallocated fixture resources are labeled as such. The non-capacity translation path remains intact.

On KEVEN Python 3.15.1, 27 controlled tests passed: `build/dot-pass4-venv/Scripts/python.exe -B -W error::ResourceWarning -m unittest tests.test_runtime_wire_startup tests.test_runtime_wire_cleanup tests.test_runtime_wire_capacity tests.test_runtime_wire_capacity_diagnostics tests.test_runtime_presence_admission`. Fakes covered the 13 s readiness path, both deadline ceilings, hold loss, setup ordering, the non-capacity path, and early failure with cleanup and preserved primary error. No WSL commands or disposable fixture processes were launched by these tests. The workload, admission and security controls, request budgets, drain and cleanup limits remain unchanged. Native short and long runs remain held.

### Corrected 120-second S13 diagnostic: PASS, exact cleanup confirmed

Measured clean `afe7895e6d4c95db847e283c8854e5a8644b1377`, authorized by #75 comment 7386321584. KEVEN, Windows Python 3.15.1, Ubuntu-22.04 WSL in mirrored mode, PostgreSQL 17.12 (170012), pinned Caddy 2.11.9. Command (existing disposable dependency directory as `$d`):

```text
build/dot-pass4-venv/Scripts/python.exe -B -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps $d --capacity 100 --capacity-certificates shared --capacity-starts phased --capacity-reuse-tls --capacity-diagnostic --capacity-seconds 120
```

- Exit 0; complete at 120.069 s: **800 heartbeats / 400 recoveries / 8 legacy inspections**, 100 healthy, zero pending or unfinished lanes. No worker/controller error. 2,300 requests on reused TLS, zero issuance 429s, issuance high-water 601; p99 0.1056 s, max 0.1741 s; eight lock samples, zero sampled waiters; max start lateness 0.0169 s.
- Exact cleanup passed: paired SIGTERM 0.88 s; containers, networks, Windows/WSL listener on port 57212 and TLS workspace absent; CNG keys/leaves and WSL hold verified; same-run firewall digest matched. Supplemental loopback probe indeterminate, not used as proof of absence.
- This passes the short gate only. It does not accept S13 or permanently approve 750. Short result and cleanup were posted before starting the one conditional long run (Issue #75 comment 7386472902).

### Corrected 900-second S13 shared-certificate run: PASS, exact cleanup confirmed

Started only after the short run passed and verified its teardown; same exact clean code `afe7895e6d4c95db847e283c8854e5a8644b1377`, host and software versions, with no fixture overlap. Same command as above with `--capacity-seconds 900` replacing `--capacity-seconds 120`. The 750/minute trial profile and all other reviewed criteria were unchanged.

- Exit 0; complete at 900.066 s: **6,000 heartbeats / 3,000 recoveries / 60 legacy inspections**, 100 healthy, zero pending or unfinished lanes. No worker/controller error. 17,900 requests on reused TLS; zero issuance 429s; rolling issuance high-water 600. Heartbeat p99 0.3534 s, max 0.3893 s. 60 lock samples, zero sampled waiters; maximum start lateness 0.0173 s.
- Exact cleanup passed: paired SIGTERM 0.85 s; fixture containers, networks, Windows/WSL listener on port 54821 and TLS workspace absent; CNG keys/leaves and WSL hold verified; same-run firewall digest matched. Supplemental loopback probe was indeterminate, independent of the successful inventories.
- Both authorized invocations are consumed. These are passing measurements on the 750 candidate, not permanent profile adoption or full S13/Pass 4 acceptance. Historical failures are unchanged. No further capacity run, production operation, G2/G3 activity, push or merge was performed.

### Owner decision: 750/minute stays confined to the completed disposable trial

The application, ORM schema and ordinary harness again use the approved **600/minute** global/per-certificate ceiling. The disposable-only revision `20261203_18` is not in the current source tree; Alembic has one head, `20261203_17`. There is no runtime switch for 750. The old trial code, revision and passing measurements remain reproducible for historical inspection at pinned commit `afe7895e6d4c95db847e283c8854e5a8644b1377`, with evidence at `de909111c9341bc5d938af508fb97f7fe291d589`. Do not point the current branch at an old disposable trial database. No shared history was rewritten or deployed migration changed.

Python 3.15.1: 27 focused policy/driver/diagnostic/startup/cleanup tests passed with `python -B -W error::ResourceWarning -m unittest tests.test_runtime_presence_admission tests.test_runtime_wire_capacity_diagnostics tests.test_runtime_wire_capacity tests.test_runtime_wire_startup tests.test_runtime_wire_cleanup`. A separate disposable PostgreSQL 17.12 fixture ran three tests: `tests.test_registry_postgres.RegistryUpgradeTests.test_baseline_recovery_upgrade_retains_full_issuance_window`, `tests.test_postgres_persistence.PostgresPersistenceTests.test_native_uuid_and_named_constraints_match_alembic_metadata`, and `tests.test_runtime_sessions_postgres.RuntimeSessionPostgresTests.test_presence_issuance_exact_retry_costs_no_charge_at_capacity`. All passed; the fixture container/network were absent afterward. This checked retention of 600 charges across recovery schema upgrade, rejection of charge 601 at the DB boundary, schema parity, and exact retry/no-charge and rollback at the restored ceiling. No new native/load case, actual Agent activity, host setting change or production operation. The 750 load passes do not validate the 600 profile at the full target; remaining S13 and G2/G3 limits stand.

### PR #77 review corrections: observation freshness and application ownership

- A 429/delayed issuance or reopened protected journal no longer lets the original frozen observation claim newly measured facts. On the first in-process attempt, each dimension's age can only increase for elapsed setup/issuance time. Already-pending observations without continuous timing provenance are at least 30 seconds old when first signed. Only age changes before signing; the exact A1 issuance bytes/fingerprint, sample IDs, sequence, facts and provenance remain frozen. A signed uncertain mutation is reconciled through its signed recovery child, never repeated.
- The Backend also conservatively subtracts the exact server proof issue-to-final-settlement interval from freshness. This can overlap the local elapsed interval and expire a sample early; it cannot extend freshness. Signed bodies, original receipts, lease and expiry rules, proof consumption and receipt recovery are unchanged. If revalidating wider elapsed age exceeds the existing observation size bound, the exact parent is reconciled instead of signing a stale age.
- Moved `ConnectorPulsePort` to the application contracts and `ChangeParticipation`, `HeartbeatClientReceipt` and `HeartbeatClientRecovery` to application models. Updated the consuming imports and backend/frontend local contracts.
- KEVEN Python 3.15.1, existing Pydantic 2.14.4: 25 focused tests passed, including delayed issuance/acknowledgement, different ages across the dimensions, journal codec round-trip, and signed receipt reconciliation with no replay. `python -B -W error::ResourceWarning -m unittest discover -s tests`: 420 discovered, **258 passed, 162 skipped** with external/native fixture settings unset. Git whitespace passed. No native, PostgreSQL fixture, load, provider, host change or production verification in this correction. 600/minute policy and migrations unchanged; G2/G3 closed.

### PR #77 follow-up: account for Windows pulse setup before the client starts

`WindowsBoundPulse.send` now captures the same-process monotonic receipt instant before its first journal read or selected wire open. The heartbeat client uses that instant only for a new intent's first signature, adding elapsed setup time to each original dimension independently. Queued/reopened intents without continuity remain conservatively stale; signed-uncertain attempts still take the recovery-only path. Exact A1 issuance bytes, sample identity, deadlines, server proof-age deduction, lease, and the 600/minute policy are unchanged.

Three deterministic regressions use the actual Windows composition and heartbeat client with fake journal, transport and encoder: four-second wire reopen, three-second journal setup, and queued issuance plus signed acknowledgement recovery. On the previous head the two setup-age checks failed and the no-replay check passed. After the fix, Python 3.15.1: 28 focused tests passed, and `python -B -W error::ResourceWarning -m unittest discover -s tests` discovered 423 tests (261 passed, 162 external/native fixture skips). No native helper, load, provider, host or production operation ran; G2/G3 remain closed.

### PR #77 follow-up: G1 evidence mapping and focused offline gaps

See the [G1 closure matrix and proposed execution plan](agent-registry-pass4-g1-closure.md). This change adds tests and documentation only; the executable source, migrations, and 600/minute policy are unchanged from the offline-approved head. Prior 750 runs are history, not acceptance under 600. The remaining matrix is open where acceptance lacks evidence; G2/G3 stay closed.

KEVEN Python 3.15.1: deterministic focused suite **15 passed**; offline discovery **433 total, 264 passed, 169 external/native fixture skips**. Both used `-B -W error::ResourceWarning` with no native execution; offline discovery explicitly cleared the external fixture variables in the test process.

```powershell
& build/dot-pass4-venv/Scripts/python.exe -B -W error::ResourceWarning -m unittest tests.test_runtime_pass4_foundation tests.test_runtime_presence_admission tests.test_runtime_capability_policy tests.test_runtime_recovery_plan
& build/dot-pass4-venv/Scripts/python.exe -B -W error::ResourceWarning -m unittest discover -s tests
````

Isolated Ubuntu-22.04 WSL/PostgreSQL 17.12, Python 3.15.1, disposable fixture with restricted application role: first focused subset **6/6 passed** in 7.112 s. The first expanded batch **9 passed / 2 errors** in 11.636 s: both replacement-order tests tried to create a second active synthetic Owner session and hit `uq_owner_sessions_active_owner` before runtime settlement. The helper now reuses the existing synthetic Owner session where present and creates a distinct consumed synthetic grant; no product code changed. Re-running the identical expanded selection produced **11/11 passed**, no skips, in 11.792 s. Fixture container and network were verified absent after each run. The tests exercise real disposable DB state, synthetic signed requests and scoped app pools, not native or provider execution.

```powershell
$ErrorActionPreference='Stop'
$f=Join-Path $env:TEMP 'lh-dot73-16a229fe5cca467387c045f7e56bc5e6'
$l=(wsl -d Ubuntu-22.04 -- wslpath -a ($f.Replace('\','/'))).Trim()
if ($LASTEXITCODE -or -not $l.StartsWith('/mnt/c/')) { throw 'Disposable fixture path is unavailable' }
$prefix='tests.test_runtime_sessions_postgres.RuntimeSessionPostgresTests.'
$cases=@('test_presence_settlement_rechecks_revoked_leaf_after_public_key_read','test_presence_settlement_rechecks_suspension_and_reactivation_after_public_key_read','test_presence_recovery_closes_never_issued_parent_and_prunes_terminal_detail','test_presence_exact_issuance_and_charge_survive_fresh_worker_pool','test_presence_expiration_is_rechecked_after_real_registry_lock_wait','test_signed_presence_renewal_and_recovery_close_without_replay','test_competing_signed_heartbeats_accept_one_sequence_without_second_renewal','test_heartbeat_commit_does_not_rebase_preapproved_replacement','test_replacement_commit_fences_prechecked_old_heartbeat','test_replacement_requires_exact_signed_mode_then_swaps_the_approved_slot_once') | ForEach-Object { $prefix+$_ }
wsl -d Ubuntu-22.04 -- python3 "$l/pg-suite.py" "$l/deps" @cases tests.test_registry_postgres.RegistryPostgresTests.test_capability_verification_preserves_history_and_refuses_old_pass_after_failure
```

### Codex takeover: focused transaction boundaries

Craig transferred Issue #75/PR #77 implementation and acceptance coordination to
Codex. Work continues in the existing PR, from Codex's isolated checkout and Lead
App identity. Dot's checkout/history is preserved. No product, migration or policy
change is part of this checkpoint. G1 is incomplete; new native/load execution
awaits its explicit release and G2/G3 remain closed.

Fifteen additional tests close specific gaps in S05/S06/S08/S09/S15/S16/M01 and
part of A01. Real signatures and restricted-role PostgreSQL transactions check
independent certificate/proof expiry after an observed Registry lock wait;
post-lookup key, association and parent lifecycle changes; both heartbeat versus
rotation/migration activation orders; pre-commit issuance rollback; expired
recovery-child succession; and observation-cache pressure with nonempty audit
and authority history. Observation DTOs accept eight combined claims and exactly
4 KiB, rejecting nine and 4,097 bytes. The retained signed-heartbeat fixture was
factored into a test-owned preparation helper, without production abstraction.

Exploratory verification used baseline
`3ee10a44f91f6ede1dc47cf5d4a4dd2cc4e17ec4` plus the working test delta:

- Python 3.15.1 Windows heartbeat-client tests: **9 passed**. The first byte-limit
  test fixture could grow only to 3,621 bytes, so its boundary assertion failed.
  Adding valid inference metadata made a legal 4,096-byte envelope; no product
  code was changed to make it pass.
- Actual isolated Linux/Python 3.15.1/PostgreSQL 17.12, restricted runtime role:
  Session suite **42 passed** in 50.282 s, then the five new transition/pruning
  cases **5 passed** in 3.907 s. No skips/errors/failures. Each invocation used
  read-only source mounts, an internal temporary network, no published DB port,
  bounded execution, and positively confirmed exact containers/network absent.
- Commands inside the already configured development/test environment:
  `python -B -W error::ResourceWarning -m unittest tests.test_runtime_heartbeat_client -v`
  and `python -B -W error::ResourceWarning -m unittest tests.test_runtime_sessions_postgres -v`.
  The five later additions were selected by their explicit unittest names before
  the combined checkpoint verification below.

These are DB/typed-input witnesses. Seeded certificate expiry is not TLS/DER
expiry; withholding a committed recovery return value is not actual packet loss.
Pruning checks six populated security/history tables, not an empty capability
history table. Remaining native, load, capability-history and G2 assertions stay
explicit in the [closure matrix](agent-registry-pass4-g1-closure.md).

**Combined checked source commit:**
`f8b7d6780648d7dbb39737c164fb4422d7d782bd`, clean before both runs.
Windows Python 3.15.1/Pydantic 2.14.4 discovery: **448 total, 266 passed,
182 external/native fixture skips**, 1.994 s. Actual isolated Linux Python
3.15.1/PostgreSQL 17.12, including restricted-runtime-role checks: **448 total,
437 passed, 11 external/native fixture skips**, 140.564 s. Both ran
`python -B -W error::ResourceWarning -m unittest discover -s tests -v` using
the existing pinned environment; no errors or failures. The Linux fixture used
the previously recorded image/dependency closure, read-only source mounts,
internal temporary network, no published DB port and positively confirmed its
two exact containers and network absent after completion. Windows discovery
cleared external fixture configuration in its own process before discovery.

Static review parsed 114 changed Python files, checked 161 local Markdown
targets and eight matrix evidence anchors, matched all 49 unique matrix keys,
confirmed no misplaced Protocols, passed `git diff --check` and confirmed
`_archive/` unchanged. Application, migrations, native helpers and capacity
fixture remain byte-for-byte unchanged from `3ee10a4`. This subsequent
evidence-only commit does not imply that skipped native/load/provider tests ran.
No full G1/S13 acceptance, independent approval of Codex's new delta, merge or
Issue closure is claimed.

### Approved 600/minute short diagnostic: FAIL; conditional long run not started

Craig explicitly approved one short run at clean
`0dc5b998e2560e6b1a93761447a19c7991e80b85`, then one 900-second run only if
the short case fully passed with cleanup confirmed. Codex executed the short
case once on KEVEN on 2026-12-03, 20:06:20.219551–20:08:46.237851 UTC.
The conditional long case was **not started** because the short case failed.
No other cell, retry, tuning, resync or host change followed.

The reviewed command and limits were unchanged:

```powershell
& $py -B -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps $d --capacity 100 --capacity-certificates shared --capacity-starts phased --capacity-reuse-tls --capacity-diagnostic --capacity-seconds 120
```

Codex used its existing Python 3.15.1 environment (Pydantic 2.14.4,
http-message-signatures 3.0.0, http-sf 1.5.0), appending the already reviewed
Windows dependency overlay after native site packages and dispatching the same
module/arguments with `runpy`. Nothing was installed. PowerShell 7.6.9;
PostgreSQL numeric version 170012; existing mirrored WSL. Preflight verified
the existing Python image `sha256:a8f473fd10e031056c8c543de8089df2dea5605ac0a06e355ef9c294c77ece48`
and the previously recorded Caddy/PostgreSQL image digests, with no competing
fixture containers. Caddy published only `127.0.0.1:59943`; backend/DB ports
were unpublished. No source edit occurred before or during the invocation.

| Measurement | Observed result |
| --- | --- |
| Process / measurement | Exit 1; incomplete after 88.598 s; invocation including setup/cleanup 146.018 s. |
| Accepted completed work | 584 heartbeats, 291 recoveries, 6 legacy inspections; required 800/400/8. |
| First worker failure | Lane 56, parent issuance, 13 attempts, at 88.2887 s: typed `FixturePresenceLimited`. |
| State at stop | 100 live leases, 1 pending proof, zero unfinished lanes; not successful completion. |
| Limit / denials | Issuance high-water 600; 62 typed issuance 429s. |
| Completed-request latency | p99 0.8255 s; max 2.697 s. These exclude unfinished work and do not override the failed count/deadline criterion. |
| Sampling | Six lock samples, zero sampled waiters; max start lateness 0.0166 s; 1,719 requests on reused TLS. |

All 48 retained first/recent denial samples identify `global_window` at
`window_charge`, with both global and certificate windows holding 600 charges.
The final retained request (940) reports the next global expiry 104.085 ms
away, 10.774 ms Registry wait and 27.965 ms handler time. The retained samples
show no clock guard or proof-slot rejection. This establishes actual rolling
window saturation for this run; it does not establish that every possible 600
schedule fails or that a specific retry adjustment would have succeeded.

Cleanup completed within the fixture's independent 60-second budget: paired
backend exit verified; exact containers/networks and both Windows/WSL listeners
absent; all three temporary CNG keys/leaves absent; WSL hold exited; TLS workspace
absent; same-run firewall digest matched. The supplemental loopback probe was
indeterminate and was not used as proof of absence. The runner did not echo its
full generated resource tag; do not invent one. UTC, source, port and the private
log digest identify this evidence, while exact internal resource inventories
provided the cleanup witnesses. Future fixture diagnostics should echo that tag
before allocation.

Private complete log SHA-256:
`f82c7c868a5525229e2b60372121f14a47c1876383c2b0ee64afb04d58c90cf6`.
No private keys, execution secrets, signatures, bodies or real credentials are
included here. G2/G3 stay closed, PR #77 stays draft, Issue #75 stays open.
The short invocation is consumed; this record does not authorize another run.

#### Source-level diagnosis and bounded conclusion

`PresenceIssuanceWindow.charge()` enforces a strict rolling 60-second ceiling.
Issuance resolves exact retained descriptors before allocating, and only a new
allocation charges global and certificate windows in the same transaction.
The client retries only the identical unsigned descriptor; failed admission
does not create a proof or charge, and signed requests are not replayed.
No duplicate-charge defect was established in this investigation.

The planned 100 × 4 × 1.5 workload already consumes all 600 issuances/minute;
the recovery allowance is workload, not additional capacity margin. The samples
show slots expiring but the window repeatedly full at subsequent requests. With
no reserved admission order, another client can take a newly freed slot before
an older retry. This is consistent with contention/starvation at the configured
ceiling, rather than evidence for another clock correction.

There is also a conservative fixture tail: `exact_issuance()` stops when less
than one fixed backoff interval remains. An offline fake-clock counterexample
using the actual helper stops at 4.75 s of a 5-second allowance, although a
hypothetical slot becomes available at 4.8 s. This is not a replay of lane 56;
the run lacks that lane's complete attempt timeline. Neither using the final
fraction of its deadline nor changing backoff is established as a resolution of
the capacity target. No helper or application change was made to obtain a pass.

The Lead's [capacity decision proposal](agent-registry-pass4-g1-closure.md#capacity-decision-after-the-approved-600-run)
separates measured failure from the next Owner policy decision.

### Owner-approved 750 policy implementation — no renewed native execution

Craig approved [750/minute in both presence issuance scopes](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7391365791)
on 2026-12-03. The application constant, ORM check and new forward migration
`20261203_19` apply that amendment together. Revision 19 descends directly from
17; number 18 is deliberately not reused because it identifies the discarded
historical trial. No existing migration is rewritten or production database
changed. There is no runtime 600/750 switch.

The migration changes only the named array-bound constraint, preserving row
identities, certificate scope and every recorded timestamp. Downgrade is held
while any row contains more than 600 entries; it never truncates or clears a
window. PostgreSQL tests verify both populated global/certificate rows survive,
750 is accepted, 751 and NULL entries are refused, a held downgrade preserves
the schema version and data, and a compatible 600-entry downgrade/upgrade
preserves exact timestamps. The regular issuance test now independently denies
full global and certificate windows while exact retries remain free and a failed
certificate charge rolls the global write back.

All other limits, original deadlines, cadence, recovery load, leases and one-use/
replay semantics are unchanged. The fixture now echoes its generated public tag
and loopback port before allocating networks/keys, closing the prior evidence
identification omission. The conservative retry tail remains documented and
unchanged; no backoff tuning is presented as a capacity fix.

Exploratory Python 3.15.1 verification on the working delta: the first 28-test
offline selection produced eight failure entries from one diagnostic test whose
old 601-entry invalid-window fixture is now legal. Changing that fixture to 751
restored its intended malformed-window check; the same selection passed **28/28**
in 0.606 s. A focused actual PostgreSQL 17.12/restricted-role selection passed
**4/4**, no skips, in 3.419 s, with exact container/network absence verified.
That preliminary migration test used the temporary new revision number 18;
the combined checked-source run below verifies the final fresh revision 19.
Failures remain recorded; no product guard was weakened to make a test pass.

The prepared source requires independent review. The 600 short run is consumed,
and neither this policy approval nor historical 750 passes authorizes or accepts
a fresh native run. A new exact-head packet is required after review. G2/G3,
production activation and merge remain closed.

The first combined run at `76c04017d031932af5f2103496cce58ddca6b36c` discovered
449 tests: Windows **266 passed / 183 external/native skips**, 2.486 s;
actual Linux/PG **436 passed / 2 failed / 11 skips**, 141.365 s. Exact disposable
cleanup passed. One failure was a separate upgrade assertion still expecting
head 17; it now explicitly expects fresh head 19. The other was an unexpected
401 during fresh enrollment in the recovery test. That failure was investigated,
not deleted or reclassified as passing.

Sanitized in-process diagnostics used only disposable PG, synthetic WebAuthn
and generated keys. A single recovery case passed (3.656 s), but five paired
recovery/restore cases reproduced an unexpected Owner-write 401 (9 passed,
1 failed, 27.599 s). Further fail-fast diagnostic selections stopped after four
cases with another 401 (10.816 s) and a recovery 503 (10.674 s). The original
failure evidence remains; those different responses are not assumed identical.

A diagnostic with concurrent read-only wall/monotonic sampling then reproduced
an Owner authorization 401 after five cases (4 passed, 1 failed, 12.155 s): the
unrevoked Session had matching Owner/epoch but its creation and activity times
were **1,149.154 ms ahead** of the freshly sampled PG time. The Linux clock
observer independently measured **one backward step of 1,163.521 ms** and a
wall/monotonic shift of 1,165.666 ms. Rejecting this future-dated Session is the
existing intended guard, not a reason to add clock grace. This directly explains
that reproduced 401; it does not retroactively prove every earlier 401/503 had
the same origin or attribute a clock fault to the issuance amendment.

Read-only status found Windows Time stopped (`w32tm` 0x80070426), active Linux
time synchronization and repeated WSL boots in the recent journal. No service,
clock or host configuration was changed. Final ordinary-PG verification adds a
bounded read-only readiness check in the private fixture launcher: retain the
same running VM, require existing NTP synchronization and 30 seconds without a
backward step or more than 25 ms wall/monotonic drift, within 60 seconds total.
No security predicate or test assertion is relaxed. This is an environment
prerequisite, not another native capacity invocation or production change.

The first 60-second readiness attempt did not obtain the full stable window;
it stopped **before allocating a fixture**. The final private ordinary-PG
launcher allowed up to 120 seconds for existing NTP startup plus the same
30-second stable window, retaining the same foreground WSL process. It passed
after **53.984 s**, with two window starts. This changes no application/native
deadline, security predicate or host setting.

**Final combined checked source:** `d953c59044a8b2ad6fe6b3aa3dd16535be0d9b3f`,
clean before verification. Python 3.15.1 (Windows Pydantic 2.14.4):

- Windows discovery: **449 total, 266 passed, 183 external/native skips**,
  1.334 s, with external fixture variables cleared in that test process.
- Actual isolated Linux/PostgreSQL 17.12 with restricted-runtime-role checks:
  **449 total, 438 passed, 11 external/native skips**, 141.858 s, no failures
  or errors. Both recovery cases passed after the read-only clock prerequisite;
  their earlier failures are retained above. Exact temporary containers/network
  were positively confirmed absent.
- Both used `python -B -W error::ResourceWarning -m unittest discover -s tests -v`
  in the existing approved environments. No dependency install or image rebuild.
- Static checks parsed 115 changed Python files, checked 163 local Markdown
  targets/nine closure anchors, matched all 49 matrix IDs, found no misplaced
  Protocols and confirmed `_archive/` and all prior migrations unchanged.
  There is one Alembic head, `20261203_19`, directly after 17. Whitespace passed.

The subsequent evidence-only commit leaves this checked implementation unchanged.
This verifies code/storage behavior in the recorded environment; it does not
establish permanent clock stability, current native 750 capacity, G2/G3 or merge
readiness. Independent review of the actual policy delta and a fresh reviewed
native packet remain required.


### Final remaining G1 acceptance — 2026-12-03

Checked implementation/test source: `6d09f5f1be6eb907d2b1779b8addeaf4996f0d36`.
[Final results](agent-registry-pass4-g1-results.md) record commands, versions,
per-cell counts/latencies, integrity hashes, corrected fixture failures and limits.
Actual Linux Python 3.15.1/PostgreSQL 17.12/restricted role/TLS OpenBao 2.7.3:
**451/456 passed**, five Windows-only skips, **149.389 s**, all nine configured
real-vault cases executed. Actual Windows native journal/observer: **5 passed**.
Windows portable: **267/456 passed**, 189 explicit skips; frontend **176**, build,
Rust **39** and formatting passed. Skips are not passing evidence.

Four fresh assembled cases passed on this source: protected CNG/Schannel/DPAPI
lost-result recovery, actual 750-issuance sibling starvation/expiry with reserved
legacy progress, signed lease renewal with blocked native observer and no desktop,
and pre-/post-commit heartbeat/lost-recovery-issuance/established-TLS revocation.
All **23 remaining scaling cells passed** with healthy expected populations,
zero pending/unfinished work/issuance denials, worst p99 **3.9555 s**, same WSL boot
and exact independent cleanup. Small cells are 10 s smoke; three 100 cells use
120 s. The fourth 100 topology retains the earlier short/900 s proof at e1d2573;
no new long run or relabeling of that original source occurred.

Private wrapper/test-setup failures remain historical. The full-suite exit guard
was corrected and the complete suite and all four native cases repeated after the
unmounted test route was fixed. No requirement, numerical policy or verification
strictness was weakened. Source changes beyond tests/docs/rustfmt are only the
Owner-selected Codex 0.173 observer/build/schema/helper-source pins. Dependencies,
all migrations, deployment and archive are unchanged. G2 actual Codex/TUI/native
Owner walkthrough and G3 production stay CLOSED; no model/context, Hello/UAC,
production provisioning, merge or Issue closure is claimed.
