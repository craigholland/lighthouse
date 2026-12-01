# Docker Local Contract

## Last Verified (CI)

No CI exists. Record exact image IDs, checked commit and actual Compose/native
evidence in the PR; config validation alone is not execution proof.

## Scope

Production images, narrow PostgreSQL initialization, manual OpenBao operations
and the gated Caddy health-only LAN candidate.
Root compose.yaml owns topology; compose.dev.yaml owns development additions.

## Purpose

Run local PG17, one-shot Alembic, one backend worker and OpenBao while preserving
native Tauri, separate private bootstrap files and named DB/Raft/audit storage.

## Architectural Rules

- Follow [Lighthouse bindings](../docs/architecture/lighthouse-bindings.md).
- Images pin reviewed bases/digests and approved lock versions; no secrets, env
  files, tests, frontend builds or machine configuration are copied into production.
- Backend and migrate share one non-root image. PostgreSQL packages its hook;
  deployment has no source bind mounts. Dev overrides may mount reviewed source.
- PostgreSQL init creates only roles/privileges on a fresh volume. Alembic alone
  creates/evolves application tables. Runtime is nonsuperuser without schema DDL.
- Passwords come from private readonly files, never arguments/layers/tracked SQL literals
  or logs. Actual Linux host ownership/mode must support file-backed secrets.
- Health waits for bootstrap completion and final TCP PostgreSQL readiness;
  migration success gates backend startup. No repair/reset fallback.
- Database and vault have separate internal networks; no published storage ports.
  API publication is 127.0.0.1:8000, one worker. Vault uses verified TLS/manual
  Shamir, restricted AppRole and independent audit volume. No root/share backend mount.
- Owner initialization waits for reviewed custody/threshold approval. Operator console
  runs in private TTY with logging none, never unattended or inside backend.
- Caddy 10002:10002 receives only server chain/key, public client CA and readonly
  public leaf allowlist. Never CA signing keys, client private keys or DB/Bao
  credentials. CA validation AND full-leaf verification are mandatory. Exact bare
  health GETs only; all caller/identity headers removed, private filtered logs.
- Caddy/backend alone join the dedicated internal proxy network. Caddy alone also
  joins an ordinary ingress bridge (Owner-approved exception: Engine 29 does not
  publish internal-only containers). Caddy has no storage/backend-outbound membership. No
  container-driven host firewall/profile/WSL/router mutations. Owner-approved
  manual host setup is separate from deployment. Native backend publication stays
  127.0.0.1:8000; machine certificates grant no application identities.

## Allowed Dependencies

Pinned Python 3.15.1, PostgreSQL 17.12, official MPL-2.0 OpenBao 2.7.3 and official
standard Apache-2.0 Caddy 2.11.9. Existing pip,
Docker Engine and Compose plugin; no new manager, CI, packages or supervisor.

## Public API / Key Exports

backend/Dockerfile builds the application/migrator image. postgres/Dockerfile
packages initialize-roles.sh. openbao/Dockerfile pins official MPL-2.0
OpenBao 2.7.3; HCL selects persistent single-node Raft/TLS and a protected audit device.
The operator console is manual-only and is never mounted in the backend. The [operator guide](../docs/development/docker.md)
defines configuration, permissions, image updates and operational commands.

## File Index

| Path | Responsibility |
| --- | --- |
| backend/Dockerfile | Locked runtime dependency closure, app/migration source and uid/gid 10001. |
| postgres/Dockerfile | Pinned PostgreSQL plus packaged one-time hook. |
| openbao/ | Pinned Raft/TLS image, narrow policies and manual operator console. |
| postgres/initialize-roles.sh | Atomic role/bootstrap permissions, protected file reads and completion marker. |
| caddy/Dockerfile, caddy/Caddyfile | Pinned standard binary, nonroot TLS/leaf verification, exact health admission and safe logging. |
| caddy/check_deployment.py | Readonly resolved-Compose preflight; diagnoses internal-only publication and accidental exposure. |

## Known Gaps / Future-State Notes

OpenBao is implemented with manual Shamir custody and restricted AppRole/TLS.
The permanent Owner vault was initialized under approved paper custody and manual
unseal; native GitHub/account/Project and physical LAN checks passed restart
verification. Final operational acceptance remains Craig's; evidence and limits
are recorded in [Caddy evidence](../docs/development/caddy-pass4-verification.md).
See [Caddy operations](../docs/development/caddy.md). No Windows/WSL autostart or
legacy data migration. No Agent authentication or communication is implemented.

## Cross-Folder Contracts

[Backend](../src/backend/__ai__.md) owns settings/API/Session lifetimes; migrations
own schema/grants. Compose secrets give each service only the needed files.
Native frontend targets the same loopback API, without direct database access.

## Verification Contract

Follow [development verification](../docs/development/__ai__.md#verification-contract)
and the [Docker guide](../docs/development/docker.md#verification-limits): actual
cold start, failure gating, role/mount/log checks, persistence through recreation,
dev/deployment separation and native connectivity with isolated data. Never run
destructive volume cleanup against an unverified project or Owner database.
