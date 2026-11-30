# Docker Local Contract

## Last Verified (CI)

No CI exists. Record exact image IDs, checked commit and actual Compose/native
evidence in the PR; config validation alone is not execution proof.

## Scope

Production image construction and the narrow PostgreSQL initialization hook.
Root compose.yaml owns topology; compose.dev.yaml owns development additions.

## Purpose

Run local PostgreSQL 17, one-shot Alembic and one backend worker while preserving
native Tauri, private file-backed database credentials and named database storage.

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
- Database is internal-only; API publication is 127.0.0.1:8000. One worker.

## Allowed Dependencies

Pinned Python 3.15.1 slim-bookworm and PostgreSQL 17.12 bookworm. Existing pip,
Docker Engine and Compose plugin; no new manager, CI, packages or supervisor.

## Public API / Key Exports

backend/Dockerfile builds the application/migrator image. postgres/Dockerfile
packages initialize-roles.sh. The [operator guide](../docs/development/docker.md)
defines configuration, permissions, image updates and operational commands.

## File Index

| Path | Responsibility |
| --- | --- |
| backend/Dockerfile | Locked runtime dependency closure, app/migration source and uid/gid 10001. |
| postgres/Dockerfile | Pinned PostgreSQL plus packaged one-time hook. |
| postgres/initialize-roles.sh | Atomic role/bootstrap permissions, protected file reads and completion marker. |

## Known Gaps / Future-State Notes

OpenBao and live container GitHub authorization await Pass 3. Linux has no
compatible protected store/fallback. LAN/authenticated distributed readiness is
Pass 4. No Windows/WSL autostart installation, data migration or SQLite retirement.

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
