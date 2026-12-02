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

These guides document the current native UI, readonly metadata APIs, protected
GitHub/account/Project workflow and PostgreSQL operator/verification steps.

## File Index

- [Docker operations](docker.md): images, private bootstrap, roles, Compose and persistence.
- [PostgreSQL](postgresql.md): schema, transactions, configuration and provisioning.
- [Workspace](workspace-ui.md): navigation, local processes/security and native limits.
- [Projects](projects.md): immutable association, validated models and CRUD.
- [Repo Accounts](repo-accounts.md): owner metadata and query behavior.
- [GitHub authorization](github-authorization.md): App setup, protected storage,
  refresh/recovery and local security.
- [Repository registration](repository-registration.md): discovery/fresh Save and HTTP.
- [Add Project](add-project.md): frontend admission/drafts/recovery/live acceptance.
- [Clean provisioning](database-upgrade.md): no legacy migration.
- [OpenBao](openbao.md): TLS, restricted authentication, manual custody and coordinated recovery.
- [Caddy](caddy.md): health-only mTLS candidate, manual leaf custody/revocation and gated host ingress.
- [Pass 4 evidence](caddy-pass4-verification.md): isolated, physical-client and permanent-deployment results and limits.
- Agent Registry planning: [five-pass roadmap](agent-registry-roadmap.md),
  [Pass 1 design](agent-registry-pass1-design.md), [Owner handoff](agent-registry-pass1-handoff.md)
  and [preflight record](agent-registry-pass1-preflight.md). Pass 1 is merged with
  recorded review/acceptance limits. The [Pass 2 Owner handoff](agent-registry-pass2-handoff.md)
  and [Lead investigation](agent-registry-pass2-investigation.md) define the scope.
  See the [Pass 2 Registry contract](agent-registry-pass2.md) for implemented behavior and verification limits.
  Pass 2 is merged. The [Pass 3 handoff](agent-registry-pass3-handoff.md),
  [approved security design](agent-registry-pass3-design.md) and
  [investigation/evidence](agent-registry-pass3-investigation.md) define the scope.
  Pass 3 is merged through PR #74 at `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`;
  its reviewed head is `60deb39c14f7ef734ffdc0b7330f9c10bbf3c872`.
  Production operations remain separately gated.
  The [Runtime client contract](agent-registry-runtime-client-contract.md) defines
  the provider-independent boundary for the Pass 3 harness and future Pass 4 adapters.
  See [Pass 3 disposable verification](agent-registry-pass3-verification.md) for
  proof of the paired listener and exact Caddy path, with acceptance limits.
  Pass 4 G1 is in implementation: [investigation](agent-registry-pass4-investigation.md),
  [consolidated design](agent-registry-pass4-design.md) and
  [gated handoff](agent-registry-pass4-handoff.md). All nine Owner decisions are
  approved: D1–D5, autonomous Connector and A1/B1/C1. Specification v2.5 preserves
  immutable v2.3/v2.4 traceability. The Machine-local background Connector owns
  internal heartbeat independent of the desktop. Approved idempotency/UUIDv5/cache,
  honest Unknown actual Codex generation and accepted shared-certificate availability
  risk are settled architecture, not pending policy. Final design and nine-slice
  Dot handoff are approved. Craig explicitly released G1 in
  [Issue #75](https://github.com/craigholland/lighthouse/issues/75) against
  documentation commit `5efcc2191f69f788c45ad8a07d83be0587b2095a`. The linked
  release supersedes only earlier G1 gate wording; the nine decisions remain
  binding. See the [G1 evidence and remaining acceptance](agent-registry-pass4-verification.md).
  Approved decisions include dedicated bounded presence budgets/
  sizing, separate Owner ParticipationMode and explicit Busy/specification
  clarification, method-specific verification applicability, neutral contracts
  with Windows-first custody, and distinct declaration/evidence/Owner attestation.
  Linux production Connector support is deferred beyond Pass 4 and Lighthouse 1.0;
  backend Linux/wire tests stay. G2 (actual Agent operation) and G3 (production
  activation) remain **CLOSED**. Interactive Owner/Hello/UAC approval gates
  are unchanged.

## Known Gaps / Future-State Notes

One backend process/worker and loopback operation; process-local attempts/recovery.
No hard provider cancellation or database/vault atomicity. Local Compose is
implemented, including GitHub-specific OpenBao retention. Sealed/unavailable vaults
leave metadata usable. The health-only mTLS Caddy candidate is implemented for
internal/loopback and Owner-approved physical-client testing. The Owner approved a
separate ingress bridge because Engine 29 cannot publish an internal-only container.
Private host configuration, physical health/route/direct-port/revocation and restart
evidence are recorded. The permanent PostgreSQL/OpenBao deployment and native
GitHub/account/Project workflow passed restart verification. Final operational
acceptance remains Craig's. Machine certificates do not establish Agent identity
or messaging, and these results do not prove future functional capabilities.

## Cross-Folder Contracts

[Backend](../../src/backend/__ai__.md) owns authoritative eligibility, UUIDs,
transactions and persistence. [Frontend](../../src/frontend/__ai__.md) owns typed
transport/UI state and exact IDs, retaining current wire behavior. These guides
must track both; do not retain obsolete SQLite runtime instructions.

## Verification Contract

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

Coverage includes native domain/model behavior, fake repositories/stores, actual
PostgreSQL CRUD/UUID/BIGINT/constraints, commit/rollback across repositories,
nested rollback-only behavior, disabled autobegin/worker affinity, read-only
enforcement, resource cleanup, concurrency, refresh/reconnect, ambiguous commit,
Alembic fresh provisioning/downgrade/failure and API/security/wire regression.
Provider/store probes verify zero checked-out database connections during I/O.
Direct legacy tests are retired; meaningful storage/workflow coverage uses PG.
Configure `LIGHTHOUSE_TEST_OPENBAO_ADDRESS`, `LIGHTHOUSE_TEST_OPENBAO_CA_FILE`,
`LIGHTHOUSE_TEST_OPENBAO_ROLE_ID_FILE`, `LIGHTHOUSE_TEST_OPENBAO_SECRET_ID_FILE`
only for a disposable initialized/unsealed TLS vault with the reviewed policy.
Actual vault tests cover conformance, permissions, renewal, auth failure and
real-vault/PG workflows, asserting zero checked-out connections during HTTPS.
Missing vault config skips tests and does not satisfy complete verification.

For actual Linux, build [tests/linux.Dockerfile](../../tests/linux.Dockerfile) with
a clean context containing requirements-runtime.lock, requirements-dev.lock, pyproject.toml, alembic.ini,
migrations, src/backend and tests. Run on a disposable network with PostgreSQL 17,
injecting `LIGHTHOUSE_TEST_DATABASE_URL` from a protected env file and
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
a sealed/unavailable vault; synthetic provider fixtures never establish live authorization. Do not inspect real protected credentials,
seed the Owner database or change App permissions. Restore any paused ordinary
runtime and verify its data was not modified. Record actual screenshots/observations
and limitations. Synthetic connectivity is not live GitHub acceptance.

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
