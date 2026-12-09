# Local Docker deployment

Lighthouse runs PostgreSQL 17, a one-shot Alembic migrator and one Backend worker
through the authoritative root `compose.yaml`. Tauri remains native Windows.
`compose.dev.yaml` adds development builds/read-only source mounts. Base deployment
uses versioned built images, with no source bind mounts. GitHub credential operations
use the private encrypted file store; unavailable storage leaves metadata/DB readiness usable.

The [Pass 4 Caddy candidate](caddy.md) adds a gated service with a health-only
mTLS listener, private file-based PKI and public leaf allowlist. **Read that guide
before running the full stack:** Craig approved a separate ingress bridge after
the internal-only Caddy shape could not publish ingress on Engine 29. The approved
private binding now has physical Windows-client health/route/direct-port,
revocation and restart evidence. The prior Owner vault and native GitHub/
account/Project workflow passed restart verification; see the
[acceptance evidence and limits](caddy-pass4-verification.md). Final operational
acceptance remains Craig's.
The new private configuration fields are required even when resolving Compose
for another service. Native backend publication remains 127.0.0.1:8000.

## Prerequisites

Use Linux Docker Engine with the Compose plugin, named volumes and Linux container
support. KEVEN verification uses Windows 11 Pro build 26200, WSL2 Ubuntu-22.04,
Docker Engine Community 29.0.0 and Compose 2.40.3. Docker Desktop is not required
or selected. On another Linux host, use the same images/configuration contract;
application code has no KEVEN paths or hostname dependency.

Run Docker commands from repository root **inside the Linux Engine environment**.
On KEVEN, first enter `wsl -d Ubuntu-22.04` and change to the intended checkout.
Verify `docker version`, `docker compose version` and available storage. Keep a WSL
session open while using this host: systemd services alone do not keep WSL alive.
No Windows startup task, host security-setting change or host installation is
provided. The Caddy LAN publication remains gated as described above. Request
Owner direction for missing host components.

## Private bootstrap configuration

Use a fresh explicitly selected project/volume for initial deployment. Do not reuse
the Owner's ordinary data for tests. Compose project defaults to `lighthouse`,
with volume `lighthouse_pgdata`; an explicit LIGHTHOUSE_COMPOSE_PROJECT changes
both. PostgreSQL data is a named volume, never a checkout-directory bind.

Create four different database password files outside Git/build contexts. For
example, in a Linux shell with existing OpenSSL and sudo available:

```sh
lighthouse_private="$HOME/.local/share/lighthouse"
umask 077
mkdir -p "$lighthouse_private/secrets"
chmod 700 "$lighthouse_private" "$lighthouse_private/secrets"
openssl rand -base64 36 > "$lighthouse_private/secrets/admin_password"
openssl rand -base64 36 > "$lighthouse_private/secrets/migrate_password"
openssl rand -base64 36 > "$lighthouse_private/secrets/backend_password"
openssl rand -base64 36 > "$lighthouse_private/secrets/node_password"
sudo chown 999:10001 "$lighthouse_private/secrets/"*_password
sudo chmod 440 "$lighthouse_private/secrets/"*_password
cp .env.example "$lighthouse_private/compose.env"
chmod 600 "$lighthouse_private/compose.env"
```

Run generation only for **new** files; never overwrite retained deployment secrets.
Edit the private compose.env to select absolute paths to those files and the
intended versioned image tags. Its public configuration names are documented in
[.env.example](../../.env.example); it contains no passwords. Export its path:

```sh
export LIGHTHOUSE_COMPOSE_ENV="$lighthouse_private/compose.env"
```

Local Compose secrets are readonly **file bind mounts**, not encrypted Swarm
secrets. Actual host permissions matter; Compose cannot remap file-secret uid/gid.
The pinned PostgreSQL image uses uid 999 and backend/migrator uid/gid 10001.
The protected owner-only parent directory plus physical 999:10001/0440 files lets
the required containers read them without world readability or host group changes.
Verify ownership/readability on the chosen Linux host. Never place files under a
Windows checkout or print their contents. Keep their backups protected separately
from database backups. These bootstrap files remain operator-managed.

The database gets all four files for initialization. Migrate receives only its
password; backend only the runtime password. Backend/migrate have no admin secret.
The settings boundary builds a structured SQLAlchemy URL in memory, without shell
concatenation. A native LIGHTHOUSE_DATABASE_URL remains supported, but cannot be
mixed with structured database environment fields. URLs never serve as credential
namespaces. Files accept a nonempty UTF-8 password up to 4096 bytes with terminal
CR/LF removed, total file at most 4098 bytes; embedded NUL/newlines are rejected.
Malformed/oversized/unreadable configuration fails without echoing secret/path input.

## Images and start

Build the three tags selected in the private configuration. Example tags below match
the illustrative env file; choose immutable version tags for actual deployment:

```sh
docker build -f docker/backend/Dockerfile -t lighthouse-backend:local-mvp .
docker build -f docker/postgres/Dockerfile -t lighthouse-postgres:17.12-pass3 .
docker build -f docker/caddy/Dockerfile -t lighthouse-caddy:2.11.9-pass4 .
# Full-stack start waits for the Caddy topology/host gates in caddy.md.
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" up -d --wait
```

The base file references built images, so `--build` does not build them implicitly.
For deployment, build/load them first (or pull the exact previously built versions).
No registry publication or CI is introduced. Backend and migrate use the same
image. The thin PostgreSQL image packages only its one-time role initialization
hook, avoiding a source mount in deployment.

Python base: 3.15.1 slim-bookworm pinned to
`sha256:57f8539684eacb0932ead2cb9ed1f5fc9a5995a0ed6a8cd48d6819804c9133e6`.
PostgreSQL base: 17.12 bookworm pinned to
`sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7`.
Controlled updates require a reviewed tag/digest change, rebuild, dependency and
Compose/native regression evidence. Stay on PostgreSQL major 17; no latest tag.
Do not retag a deployed version with different contents. Record actual image IDs.

Production installs exactly `requirements-runtime.lock` using pip --no-deps and
checks dependency consistency. The 20-package closure comes from approved installed
Pass 1 dependency metadata, including extras/platform markers. Development adds only
the same locked test packages and Windows tzdata via requirements-dev.lock.
No independent package resolution, new manager, OS package installation or test
suite is included in the production image. Backend/migrate run as 10001:10001 with
read-only root filesystems, bounded tmpfs, dropped capabilities and no-new-privileges.

## Startup and permissions

On a fresh volume the PostgreSQL entrypoint creates lighthousedb, then its packaged
hook creates nonsuperuser lighthouse_migrate, lighthouse_backend and lighthouse_node. The bootstrap login is lighthouse_admin.
Only database roles/privileges are bootstrapped; no application table/schema DDL.
PUBLIC database privileges and schema privileges are revoked. Migration gets
CONNECT plus public USAGE/CREATE; Backend and Node get CONNECT/USAGE. Passwords are read server-side
from mounted files, with client output discarded and statement/error-context logging
suppressed. No password literal is embedded in tracked SQL or process arguments.

The completion marker and **TCP** pg_isready prevent the temporary socket-only init
server from releasing migration early. Checks run every 5s, timeout 3s, 12 retries,
15s grace. Failed initialization remains unhealthy; do not automatically repair or
reset a retained volume. Inspect private configuration and obtain direction for recovery.

Migration waits for healthy db and executes `python -m alembic upgrade head` once.
Alembic alone creates/evolves tables. Current revision **20261206_01** removes the
legacy runtime grant and grants Backend metadata CRUD on
the existing tables, split registry privileges and SELECT only on alembic_version. Application roles cannot
create schema objects, truncate tables, alter revision bookkeeping, administer roles
or read server files. Migration owns application tables and is not a superuser.

The deployment roles must exist **before** applying the grants revision. Native/test
clusters must prepare these roles separately. Before applying the new revision to
a retained deployment, Craig must back up, provision the distinct Admin, Backend,
Node and migrate access, and update private Compose configuration. Do not repurpose
postgres or rename legacy roles automatically. The init hook only handles fresh volumes.
No retained deployment under this pilot was changed.
Adding a role after a revision was stamped does not replay grants. Replacing secret
files does not rotate existing PostgreSQL passwords. Both need a deliberate reviewed
operator action; initialization hooks run only on an empty volume.

Backend depends on migration **successful completion**, not merely container start.
Failed migration blocks a fresh backend start. Repeated head upgrades are safe;
an updated reviewed image runs migration before its backend. Imports/startup/API
access never run migrations or repair tables. API preflight still rejects wrong
PostgreSQL major or mismatched revision.

## Networking, health and credentials

Backend port publication is only `127.0.0.1:8000`. It explicitly binds 0.0.0.0:8000
**inside** its container; native CLI remains 127.0.0.1 by default. PostgreSQL has no
host publication, only internal Docker DNS `db`. Migration and database share an
internal network. Backend also has an outbound bridge for normal host publication
and provider egress. The separate Caddy candidate uses one explicit private
LAN HTTPS publication through its approved ingress bridge and external Owner
binding. [Operational gates](caddy.md#deployment-status-and-owner-gates) still apply.
The desktop uses application interfaces, never direct database connections.
Agent interfaces are composed by the separate Node overlay.

GET `/health/live` reports process responsiveness without database/provider/credential-store
access. GET `/health/ready` checks PostgreSQL 17 plus exact Alembic head in a short
readonly scope, with sanitized/no-store results. It does not claim GitHub readiness.
The internal health probe has a 3s HTTP bound (Docker timeout 5s), every 10s,
3 retries, 15s grace. Existing finite database connect/pool/query limits apply;
HTTP cancellation is not hard server-work cancellation. Graceful shutdown disposes
the engine; stop grace is 30s. There is one Uvicorn worker.

Public App ID/slug, environment and log level are public inputs; password files
and the Fernet key are private. The [credential storage guide](credential-storage.md)
describes explicit key provisioning on the selected Linux Engine host. Compose
mounts `LIGHTHOUSE_CREDENTIAL_KEY_FILE` read-only into Backend only. The image
initializes permissions for the fresh project-scoped `github_credentials` volume;
only Backend mounts it. No Node/migrate/Caddy access. Do not change host permissions
or existing volumes automatically if setup is unusable.

`/health/credentials` is independent of process/DB readiness and reports a key-format
and directory-usability hint, not retained decryption or GitHub access. Ordinary
restart uses the same key file and volume. `down` preserves volumes; volume deletion
is destructive. There is no OpenBao service or automatic migration from the prior
Owner deployment.

### Native desktop transport (MVP-11)

Backend HTTP now serves only health. Vite has no desktop API proxy. A plain
browser cannot run native desktop commands. Caddy still allows only its two
health GETs, never native RPCs or protected storage readiness.

For the native desktop, include `-f compose.desktop.yaml` after the existing
Compose files. This adds a TLS listener to the existing Backend process; it
does not give Caddy, Node or the WebView the native Owner credential. The
container listens on port 50051 and publishes only on 127.0.0.1, matching the
standalone native Backend and Tauri defaults. Set
`LIGHTHOUSE_DESKTOP_PORT` to a different unused host port for an isolated run.

Supply absolute paths to the server certificate for localhost, its private key
and a separately protected native Owner bearer via
`LIGHTHOUSE_DESKTOP_TLS_CERT_FILE`, `LIGHTHOUSE_DESKTOP_TLS_KEY_FILE` and
`LIGHTHOUSE_DESKTOP_OWNER_TOKEN_FILE`. Keep those files outside the checkout
and readable only by the intended operator/service. Do not reuse the Node
service principal or a provider credential. Set `LIGHTHOUSE_ENROLLMENT_PORT`,
`LIGHTHOUSE_ENROLLMENT_CA_FILE` and `LIGHTHOUSE_ENROLLMENT_TOKEN_FILE` in
the native desktop process to the published port, issuing CA and corresponding
private bearer file. No global trust-store change or TLS bypass is required.
Confirm an actual native Projects read before starting a timed GitHub workflow;
the HTTP container health check is not evidence of native TLS readiness.

For native Python (without Compose), set `LIGHTHOUSE_ENROLLMENT_PORT` to the
same unused loopback port in Backend and Tauri. In Backend set
`LIGHTHOUSE_ENROLLMENT_TLS_CERT_FILE`, `LIGHTHOUSE_ENROLLMENT_TLS_KEY_FILE`,
and `LIGHTHOUSE_ENROLLMENT_TOKEN_FILE`. In Tauri set
`LIGHTHOUSE_ENROLLMENT_CA_FILE` and the matching `LIGHTHOUSE_ENROLLMENT_TOKEN_FILE`.
Keep server private-key material out of Tauri. By default the native Python
listener stays on loopback; HTTP `--port` does not configure native gRPC.

Use the Active/Inactive filter in Projects to revisit retained history. An
inactive repository remains registered; inspect the existing Project and
reactivate it rather than saving again. An unconfirmed Save must be checked
against all Project states before considering another explicit attempt.

## Development

```sh
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" -f compose.yaml -f compose.dev.yaml up -d --build --wait
```

The overlay builds all three images, sets development environment and mounts backend
source/migrations/config readonly. It reuses the base graph, roles and PostgreSQL.
It also mounts the reviewed Caddyfile readonly. It installs no debugger/reloader
dependency; restart backend after source edits.
Changing migrations requires the explicit reviewed migration/start sequence.
To return to deployment, use the base file alone and recreate affected services;
inspect mount configuration before declaring deployment evidence.

## Operations and data preservation

All commands below run from repository root with the same private env file and
explicit file list (add `-f compose.dev.yaml` only when deliberately in development).

```sh
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" ps -a
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" logs -f backend
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" logs -f db
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" logs migrate
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" run --rm --no-deps migrate python -m alembic current
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" restart backend
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" down
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" up -d --wait
```

`down` preserves the named PostgreSQL, encrypted credential and Caddy log volumes. Container restart/recreation, backend
rebuild/replacement and ordinary down/up preserve its data. Inspect selected
configuration with `config --quiet` / `config --services` and `ps -a`; inspect image
IDs and mounts without printing secrets. After an image update, build its new tags
and use `up -d --wait` so migration and backend are recreated as required.
Use `docker inspect` State.Health for actual readiness, not just running state.

Database unavailability makes readiness/metadata fail safely. Migration failure
requires inspection and a reviewed fix before another normal up; do not skip it.
Backend startup failure is visible in status/logs. unless-stopped restarts db/backend
when the Engine is running; it does not repair schema or rerun migrations on every
Engine restart. Compose dependency ordering applies to Compose up, not Docker's
restart-policy recovery. Preflight/head checks remain authoritative. After host/WSL
restart, start the existing Engine environment and run normal up/health verification.

**Destructive action:** `docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" down -v`
deletes Compose-managed named volumes and their database/ciphertext/log contents. It is never
ordinary cleanup. Use only for explicitly authorized disposal of a clearly identified
test deployment or separately approved data destruction, with appropriate backups.

Do not use this MVP stack to remove, migrate, or repair the prior Owner vault.

## Verification limits

Follow the [verification contract](__ai__.md#verification-contract). Record actual
build/start/migration failure, runtime permissions, secret mounts/log redaction,
healthy/readiness states, persistent UUIDs after down/recreation/image replacement,
dev bind behavior and actual native metadata/error navigation. config validation
alone is not deployment proof. Use isolated project/volume/data and fake provider
fixtures where appropriate; never seed the Owner database or use real protected
credentials in tests. [Pass 4 evidence](caddy-pass4-verification.md) distinguishes
isolated proxy/storage tests from physical-client results and the separately
Owner-assisted permanent vault/native GitHub verification. Machine bindings and
PKI are not committed with this guide.

References: [Compose secrets](https://docs.docker.com/reference/compose-file/container-spec/#secrets),
[Compose merge rules](https://docs.docker.com/reference/compose-file/merge/),
[PostgreSQL logging](https://www.postgresql.org/docs/17/runtime-config-logging.html),
[WSL systemd lifetime](https://learn.microsoft.com/en-us/windows/wsl/systemd/).

## MVP-03B Node composition handoff

This section records the approved deployment contract. At the MVP-03A handoff, its entry point
stopped with an explicit error rather than launching an unwired Node.
Dot implements the adapters/listeners and demonstrates them on a disposable
project before any ordinary Owner deployment is considered.

- Reuse the reviewed nonroot Python 3.15+ application image and locked dependencies.
  The independent `node` service overrides its command with
  `python -m src.backend.services.lighthouse_node`. It does not spawn Backend or
  use Backend as a supervisor. Pin compatible grpcio/official MCP SDK/redis-py/
  cryptography packages through the existing dependency process.
- Add one official pinned Redis container. Node joins the existing private
  database network, a private `node_state` network shared only with Redis, and
  private `node_rpc` shared with Backend. Backend gains only that RPC membership.
  Node receives its own PostgreSQL credential and Node TLS/service/Redis secrets,
  never Backend/Admin/migration credentials, the GitHub store/key or Runtime private keys.
- Native Node gRPC uses port 50052; MCP/health HTTP uses 8001 with the SDK's
  standard `/mcp` route. Host publication, where needed, is exclusively
  127.0.0.1. Internal Backend calls use `node:50052` with verified TLS and the
  separate Backend service credential. Runtime proof uses its own key/Session
  interfaces, never that administrative credential. Preserve existing Caddy routes,
  ingress/address approval and network separation; no additional LAN exposure.
- Node startup depends on healthy PostgreSQL, successful explicit Alembic and
  healthy Redis, never Backend/frontend availability. Check schema and the single
  persisted local identity/mode. Explicitly reconcile Node-scoped presence before
  admitting Runtimes; never reset stored SUSPENDED to ENABLED or run startup DDL.
- In one process compose gRPC, the official SDK ASGI interface and narrow FastAPI
  `/health/live` and `/health/ready`. Set interfaces_ready only after real listeners
  start, clear it on shutdown. Health GETs call queries and do not reset Sessions.
  Runtime SDK token verification and native RPCs share the application Services.
  Compose checks /health/ready over HTTPS on localhost using the mounted public
  Node CA, a 3-second probe timeout, 5-second interval and six failed attempts.
- Build worker-local PostgreSQL Sessions/Services on the worker that uses them.
  Share only the Redis client/pool and NodeProcessState across workers. Keep
  Redis/signature work outside SQL scopes and use native atomic compare/expiry
  for one-use challenges and current-token renewal. Reset only this Node's
  presence namespace, not queues/other Redis data; never use FLUSHALL/FLUSHDB.
- Readiness fails on PostgreSQL/schema/identity, Redis/reconciliation or listener
  failure. PostgreSQL loss stops every Runtime operation, including heartbeats.
  For the MVP, restore dependencies, restart Node (which reconciles stale presence),
  then reauthenticate. No automatic recovery/supervision framework is needed.
- Stop gracefully with finite RPC/shutdown waits and release resources. Compose
  owns start/stop; no Windows Service, host helper, host boot/sign-in automation,
  Docker-control API, distributed Node or broader Settings work.

Demonstrate with disposable PG17/Redis and test-only provisioned credentials:
start the independent Node; prove the private key; observe 15-second programmatic
heartbeats/60-second expiry; keep Node operating with Backend/frontend stopped;
stop PostgreSQL and verify no Runtime success, then restore/restart/reauthenticate.
Report actual SDK compatibility, privileges and loopback publication. A generic
test integration proves this Node slice; it is not a live Codex/Dot/Claude delivery
demonstration. Do not use the Owner's ordinary stack, databases or credentials.

Owner exception (December 5, 2026, Pacific): Engine 29 did not publish the loopback
ports with only the three internal networks. Craig approved the separate
[Node-only ingress overlay](../../compose.node-ingress.yaml) for disposable pilot
verification, including its normal outbound connectivity. Node retains database,
node_state and node_rpc; only Node joins the added bridge. Both host mappings
stay on 127.0.0.1. No Caddy, other service, or host configuration changes; this
does not authorize applying the overlay to the ordinary Owner deployment.

See the [disposable MVP-03B Node guide](agent_registry/mvp-03b-node-pilot.md)
for the implementation entry point, configuration and actual verification runner.
