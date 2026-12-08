# Development Documentation Local Contract

## Last Verified (CI)

No CI exists. Record local commands, working directories, exact checked commits,
versions, results and independent review in the PR. Installed tools are not proof.

## Scope

Active guides under docs/development, with architecture governed by
[Craig Architecture](../architecture/standards/README.md) and
[Lighthouse bindings](../architecture/lighthouse-bindings.md).

## Purpose

Describe actual setup, behavior and evidence limits without treating future work
or synthetic verification as approved live deployment.

## Architectural Rules

PostgreSQL 17 is the sole runtime store. Schema is explicitly provisioned by
Alembic; no startup DDL, SQLite fallback, file-path selection or legacy migration.
Services own short explicit transactions; external provider/store work runs between
database scopes, followed by current-state revalidation. Protected credentials and
private config stay outside Git/logs/examples. Live acceptance remains separately
Owner-authorized; tests do not access real protected credentials.

## Allowed Dependencies

Use existing pip/venv, standard unittest, locked frontend/npm and Cargo facilities.
No new package manager or CI. Local production-oriented Docker images and Compose
are implemented; keep development source mounts in the explicit override. Test
containers use isolated project/volume/data, never the Owner deployment.

## Public API / Key Exports

These guides document the native UI/IPC and gRPC contracts, protected
GitHub/account/Project workflows, Node/Runtime messaging and PostgreSQL
operator/verification steps. HTTP routes expose health only.

## File Index

- [Docker operations](docker.md): images, private bootstrap, roles, Compose and persistence.
- [PostgreSQL](postgresql.md): schema, transactions, configuration and provisioning.
- [Workspace](workspace-ui.md): navigation, local processes/security and native limits.
- [Projects](projects.md): immutable association, validated models and CRUD.
- [Repo Accounts](repo-accounts.md): owner metadata and query behavior.
- [GitHub authorization](github-authorization.md): App setup, protected storage,
  refresh/recovery and local security.
- [Repository registration](repository-registration.md): discovery and fresh Save over native gRPC.
- [Add Project](add-project.md): frontend admission/drafts/recovery/live acceptance.
- [Clean provisioning](database-upgrade.md): no legacy migration.
- [Credential storage](credential-storage.md): selected encrypted local GitHub store, private installation key and restart/recovery boundary.
- [Prior OpenBao deployment](openbao.md): existing Owner vault only; deferred from the MVP.
- [Caddy](caddy.md): health-only mTLS candidate, manual leaf custody/revocation and gated host ingress.
- [Pass 4 evidence](caddy-pass4-verification.md): isolated, physical-client and permanent-deployment results and limits.

## Known Gaps / Future-State Notes

One backend process/worker and loopback operation; process-local attempts/recovery.
No hard provider cancellation or database/credential-store atomicity. Local Compose
is implemented; the approved encrypted local-store handoff replaces OpenBao for
MVP. Missing/unusable protected storage
leaves metadata usable. The health-only mTLS Caddy candidate is implemented for
internal/loopback and Owner-approved physical-client testing. The Owner approved a
separate ingress bridge because Engine 29 cannot publish an internal-only container.
Private host configuration, physical health/route/direct-port/revocation and restart
evidence are recorded. The prior permanent PostgreSQL/OpenBao deployment and native
GitHub/account/Project workflow passed restart verification. Final operational
acceptance remains Craig's. Machine certificates do not establish Agent identity
or messaging, and these results do not prove future functional capabilities.

## Cross-Folder Contracts

[Backend](../../src/backend/__ai__.md) owns authoritative eligibility, UUIDs,
transactions and persistence. [Frontend](../../src/frontend/__ai__.md) owns typed
transport/UI state and exact IDs, retaining current wire behavior. These guides
must track both; do not retain obsolete SQLite runtime instructions.

## MVP-01A contract checks

From the repository root, use a dedicated Python 3.15+ virtual environment, Rust
1.93+ with Cargo, and Buf 1.76.0 on PATH. The contract Python dependencies and
the isolated Rust smoke crate have their own locks; do not update application
runtime locks to run these checks.

```powershell
$contractEnv = Join-Path $env:TEMP 'lighthouse-contracts-venv'
py -3.15 -m venv $contractEnv
$contractPython = Join-Path $contractEnv 'Scripts\python.exe'
& $contractPython -m pip install -r requirements-contracts.lock
& $contractPython -m pip check
& $contractPython tools/check_contracts.py
git diff --check
```

The checker runs Buf STANDARD lint, generates Python/gRPC
bindings and a shared descriptor, compiles the Rust APIs using Cargo `--locked`,
and checks explicit zero-enum presence in a Python → Rust → Python round trip.
It can be invoked by absolute path from outside the checkout. Generated bindings,
fixtures, and the Rust target directory are temporary. Initial schemas have no
previous wire baseline for a Buf FILE breaking comparison.

Keep Buf formatting as a separate read-only check: run
`buf format --diff --exit-code` from the repository root with a native
`diff` executable on PATH (a PowerShell alias is insufficient). Do not
treat generation or lint as a passed format check when that executable is missing.

MVP-02A adds standard Protobuf Timestamp imports and compiles the native safe-save
result whitelist in the same isolated Rust smoke. Its synthetic credential checks
cover one-use/expired downloads, replacement/revocation, uncertain commits and
save-versus-proof sequencing; no real keys, filesystem ACLs or database grants are
claimed. Those adapters/demonstrations belong to MVP-02B. On Windows, Buf formatting
may need the existing Git usr/bin directory on the process PATH for diff.exe;
do not install another toolchain merely to supply it.

This synthetic, deliberately unready status does not prove live gRPC/MCP,
durability, Docker, credential provisioning, Tauri or Agent communication.
The checker does not start Backend/Node, migrate a database, access protected
credentials or invoke an Agent/model. For domain tests, use the separate
development environment and test commands under the verification contract below.
Run the focused enrollment check with `.\.venv\Scripts\python.exe -m unittest
tests.test_registry_contracts tests.test_runtime_credentials tests.test_domain
tests.test_project_service tests.test_repo_account_service -v` from the root.

For MVP-03A also run `tests.test_runtime_participation`. Its synthetic checks cover
one-use proof, one current Session, heartbeat/expiry, current authority, suspended
Node behavior, PostgreSQL failure and explicit recovery/readiness. This is not
real Redis/cryptography/container evidence; MVP-03B supplies that demonstration.

For MVP-04A also run `tests.test_message_contracts`, `tests.test_project_participation`
and `tests.test_communications`. They cover immutable identity, the three-state
Envelope, occupancy, durable-acceptance sequencing, correlated historical evidence
and role privacy using explicit fakes. The shared generator now round-trips a
PENDING Envelope through Python/Rust as well. Neither establishes actual storage,
host delivery or Agent consumption; MVP-04B supplies those demonstrations under
the [capability acceptance outline](https://github.com/craigholland/lighthouse/issues/86).

For MVP-05A additionally run `tests.test_delivery_reliability_contracts` with the
communication/role tests. These fakes prove policy and Service scope sequencing,
not PostgreSQL locks, Redis reconstruction or recipient idempotency. The shared
wire checker also validates the new outcome-presence and retry RPC contracts.
MVP-05B demonstrates the [bounded reliability outline](https://github.com/craigholland/lighthouse/issues/87).

For MVP-06A run `tests.test_lifecycle_contracts` with the existing Project,
participation, Runtime credential/Session and communication checks, plus the wire
checker. Fakes establish policy and SQL/external-I/O ordering, not actual locks or
Redis cleanup. B records the bounded [lifecycle acceptance](https://github.com/craigholland/lighthouse/issues/88)
with disposable infrastructure; unchanged Codex host proof need not be repeated.

The existing verification contract still governs changes to application and
infrastructure surfaces. Missing disposable infrastructure is not a passed
database or integration check.

## Verification Contract

MVP-11A additionally checks Project state filtering and native inactive discovery
with `tests.test_project_service`, `tests.test_repository_discovery` and the
existing `tests.test_project_registration` behavior. The wire checker round-trips
an exact external ID above 2^53 and explicit zero-valued Project state through
Python/Rust and compiles the consumed desktop DTOs. Native/TypeScript builds do
not establish the actual Tauri-to-Compose/provider behavior required by #93.

From repository root, using an isolated environment:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "import sys, pydantic, fastapi, sqlalchemy, alembic, psycopg; print(sys.version); print(pydantic.__version__,fastapi.__version__,sqlalchemy.__version__,alembic.__version__,psycopg.__version__); assert sys.version_info >= (3,15)"
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -v
git diff --check
```

Load `LIGHTHOUSE_TEST_DATABASE_URL` privately before the suite. It must select a
disposable actual PostgreSQL 17 cluster using Psycopg; its role needs CREATEDB and
permission to drop its own generated databases. Tests create/migrate/drop only
generated `lighthouse_test_<uuidhex>` databases. No Owner database or credentials.
Missing test configuration explicitly skips PostgreSQL tests and **does not**
satisfy full verification. Record zero skips for complete acceptance.

`tests.test_redis_presence` additionally consumes `LIGHTHOUSE_TEST_REDIS_URL`,
pointing only to a disposable Redis server. Its direct production-Lua checks cover
Session replacement/expiry, observation timestamp/token comparison and targeted
challenge cleanup. Each test owns a fresh Node namespace and removes only that
namespace; no global flush or real credentials. An absent URL skips these checks.

Coverage includes native domain/model behavior, fake repositories/stores, actual
PostgreSQL CRUD/UUID/BIGINT/constraints, commit/rollback across repositories,
nested rollback-only behavior, disabled autobegin/worker affinity, read-only
enforcement, resource cleanup, concurrency, refresh/reconnect, ambiguous commit,
Alembic fresh provisioning/downgrade/failure and API/security/wire regression.
Provider/store probes verify zero checked-out database connections during I/O.
Direct legacy tests are retired; meaningful storage/workflow coverage uses PG.
For the selected MVP store, use a disposable protected installation-key file and
private ciphertext directory with the actual adapter. Verify retention/readback,
replacement/delete, missing entry versus unusable setup, wrong-key/corrupt-record
failure and Backend restart using the same key/volume through the existing account
authorization check. Store I/O must have zero checked-out database connections.
No real protected credentials are used in automated checks. Prior OpenBao-specific
tests/evidence are retired from MVP acceptance by the B replacement; an unavailable
vault is no longer an MVP prerequisite or reason to skip the new store checks.

For actual Linux, build [tests/linux.Dockerfile](../../tests/linux.Dockerfile) with
a clean context containing requirements-runtime.lock, requirements-dev.lock, pyproject.toml, alembic.ini,
migrations, src/backend and tests. Run on a disposable network with PostgreSQL 17
and Redis, injecting `LIGHTHOUSE_TEST_DATABASE_URL` and `LIGHTHOUSE_TEST_REDIS_URL`
from a protected env file and
`LIGHTHOUSE_CHECKED_COMMIT` as the exact tested SHA. No secrets in build arguments,
image layers or tracked files. The image installs the complete lock and runs pip
check; [verify_linux.py](../../tests/verify_linux.py) requires actual Linux/3.15/PG17,
runs the complete suite and fails on skips. This test image is not deployment.

From src/frontend:

```powershell
npm ci
npm test
npm run build
npm ls --depth=0
```

From src/frontend/src-tauri: `cargo check --locked`. Preserve package/Cargo locks;
no dependency expansion. Existing full frontend tests cover navigation, exact IDs,
account/device flow and Project draft/Save/cancel/recovery. Build includes tsc/Vite.

Pass 2 deployment verification additionally requires actual build/start, healthy
database → successful migration → backend ordering, intentional migration failure
blocking startup, non-root/single-worker/role/network/secret checks, data survival
after down/container recreation/image replacement, dev source mounts and base
deployment without them. Inspect logs for secret leakage including a controlled
failure after bootstrap reads its test passwords. See [commands](docker.md).

Native Windows: start the PostgreSQL API (native or Compose) and Tauri separately using the normal
8000/1420 configuration. Use an explicitly labeled isolated database with fake
provider/store data. Verify account and Project views, navigation, Add Project loading and visible
backend failure handling. Container credential operations must fail safely in
unavailable protected storage; synthetic provider fixtures never establish live authorization. Do not inspect real protected credentials,
seed the Owner database or change App permissions. Restore any paused ordinary
runtime and verify its data was not modified. Record actual screenshots/observations
and limitations. Synthetic connectivity is not live GitHub acceptance.

MVP-07A additionally runs `tests.test_conversation_changes` with existing communication,
delivery, message and inactive-discovery checks. Fakes establish scope/projection and
post-commit sequencing, not commit ordering or native reconnect. B demonstrates
the actual PostgreSQL writer boundary and missed-wake-up/stream recovery under #89.

MVP-08A runs `tests.test_node_operation_contracts` with existing Runtime/lifecycle
checks. These fakes establish mode/session/observation policy and scope separation;
B supplies actual restricted PostgreSQL/Redis, protected Settings and supported
integration evidence under #90. Mode suspension alone must not clear Sessions;
observation-only failure must not invalidate otherwise healthy participation.

Inspect production AST/imports/docstrings for absolute imports, domain purity,
service dependency direction and new module cohesion. Check active Markdown links,
examples, `git diff --check`, changed-file inventory and unchanged `_archive/`.
Independent review covers the complete final implementation and boundaries.

Pass 4 additionally runs `python -m unittest tests.caddy.deployment_checks -v`
and the separate actual-Caddy `tests.caddy.proxy_checks` suite with explicit
disposable PKI/observer configuration. Preserve all existing backend/storage and
frontend tests. See [Caddy operations](caddy.md#verification-boundaries) for setup,
manual reload/revocation, log-canary and actual remote/restart acceptance boundaries.
Container/loopback success cannot substitute for a second independently networked
machine, host firewall enforcement, actual native GUI or host/WSL restart proof.

MVP-02B's opt-in [native enrollment pilot](agent_registry/mvp-02b-native-enrollment.md)
records generation, disposable PostgreSQL/TLS and Windows file protection checks.
It does not establish Node possession, backend deployment or live Runtime readiness.
