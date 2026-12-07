# Docker Local Contract

## Last Verified (CI)

No CI exists. Record exact image IDs, checked commit and actual Compose/native
evidence in the PR; config validation alone is not execution proof.

## Scope

Production images, narrow PostgreSQL initialization, private credential storage
and the gated Caddy health-only LAN candidate.
Root compose.yaml owns topology; compose.dev.yaml owns development additions.

## Purpose

Run local PG17, one-shot Alembic, one Backend worker while preserving native Tauri,
separate private bootstrap files and named PostgreSQL/ciphertext storage.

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
- Database is internal and unpublished. API publication stays 127.0.0.1:8000,
  one worker. Only Backend mounts the private ciphertext volume and read-only
  installation key. Provision the key explicitly; no startup generation.
  Follow the [credential guide](../docs/development/credential-storage.md).
- Caddy 10002:10002 receives only server chain/key, public client CA and readonly
  public leaf allowlist. Never CA signing keys, client private keys or database/GitHub
  credentials. CA validation AND full-leaf verification are mandatory. Exact bare
  health GETs only; all caller/identity headers removed, private filtered logs.
- Caddy/backend alone join the dedicated internal proxy network. Caddy alone also
  joins an ordinary ingress bridge (Owner-approved exception: Engine 29 does not
  publish internal-only containers). Caddy has no storage/backend-outbound membership. No
  container-driven host firewall/profile/WSL/router mutations. Owner-approved
  manual host setup is separate from deployment. Native backend publication stays
  127.0.0.1:8000; machine certificates grant no application identities.

## Allowed Dependencies

Pinned Python 3.15.1, PostgreSQL 17.12 and official standard Apache-2.0 Caddy 2.11.9. Existing pip,
Docker Engine and Compose plugin; no new manager, CI, packages or supervisor.

## Public API / Key Exports

backend/Dockerfile builds the application/migrator image. postgres/Dockerfile
packages initialize-roles.sh. OpenBao sources are retained only for the
[prior deployment](../docs/development/openbao.md), not the MVP build.
The [operator guide](../docs/development/docker.md)
defines configuration, permissions, image updates and operational commands.

## File Index

| Path | Responsibility |
| --- | --- |
| backend/Dockerfile | Locked runtime dependency closure, app/migration source and uid/gid 10001. |
| postgres/Dockerfile | Pinned PostgreSQL plus packaged one-time hook. |
| openbao/ | Historical Owner vault build and manual tooling only. |
| postgres/initialize-roles.sh | Atomic role/bootstrap permissions, protected file reads and completion marker. |
| caddy/Dockerfile, caddy/Caddyfile | Pinned standard binary, nonroot TLS/leaf verification, exact health admission and safe logging. |
| caddy/check_deployment.py | Readonly resolved-Compose preflight; diagnoses internal-only publication and accidental exposure. |

## Known Gaps / Future-State Notes

The earlier Owner vault and native GitHub restart evidence is historical.
See [Caddy evidence](../docs/development/caddy-pass4-verification.md) and
[Caddy operations](../docs/development/caddy.md). Final operational acceptance
remains Craig's. No Windows/WSL autostart or legacy data migration.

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
