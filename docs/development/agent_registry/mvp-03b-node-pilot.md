# MVP-03B disposable Node pilot

This pilot runs Node as one nonroot process and uses the existing Backend image,
separate PostgreSQL role, protected service credential, official MCP Python SDK
2.3.0 and Redis 8.2.12. It does not launch or sign into a supported Agent host,
send messages, serve LAN traffic, change the Owner deployment, or add Settings.

## Start and stop boundaries

Use `compose.node.yaml` only as an explicit overlay to the base Compose file, on
a disposable project with its own volumes and secrets. Do not apply this overlay
to the usual Owner project. Build `docker/backend/Dockerfile` (it generates the
approved gRPC bindings from the versioned schemas) and the existing PostgreSQL
image from `docker/postgres/Dockerfile`. PostgreSQL/Alembic and Redis must be
healthy and the local Machine/Node registered before Node starts. A missing
installation or dependency is not a healthy idle Node.

- Node gRPC uses TLS on container port 50052. Its standard SDK Streamable HTTP
  path and the two narrow health GETs use TLS on 8001. Host mappings are loopback
  only; Docker Engine 29 did not publish them with the three internal networks.
Craig approved a [separate Node-only ingress overlay](../../../compose.node-ingress.yaml)
on December 5, 2026 (Pacific) for the disposable pilot. It adds a normal Docker gateway
(including ordinary outbound connectivity) while retaining the three internal
networks. Backend, Redis and Caddy do not join it. Both host ports remain
bound only to 127.0.0.1. No permanent Owner deployment is authorized.
- Backend uses node:50052, a trusted CA and a separate file-backed service bearer
  for proof/state. Cookies, MCP session identifiers, saved credentials, and
  the Backend bearer do not serve as Runtime proof.
- Configure `LIGHTHOUSE_NODE_CERTIFICATE_FILE`, `LIGHTHOUSE_NODE_PRIVATE_KEY_FILE`,
  `LIGHTHOUSE_NODE_CA_FILE`, `LIGHTHOUSE_NODE_SERVICE_TOKEN_FILE`, and
  `LIGHTHOUSE_REDIS_PASSWORD_FILE` in the disposable Compose environment. The Node
  certificate must verify for `node` internally and `localhost`/loopback when
  those are used by the test client. Secrets stay external to Git; mount them
  with permissions for their intended principals only. Redis needs its own
  alphanumeric file-backed password (32–256 characters); persistence is disabled.
- Backend enrollment has an optional remote proof adapter. When testing Backend
  outside Compose, set all of `LIGHTHOUSE_NODE_PROOF_TARGET`,
  `LIGHTHOUSE_NODE_PROOF_CA_FILE` and `LIGHTHOUSE_NODE_PROOF_TOKEN_FILE`. This is
  separate from native enrollment client configuration. Without the Node adapter
  or if its authority cannot be verified, possession is `UNKNOWN`. An available
  Node with no matching proof yields `AWAITING_PROOF`, never `PROVEN`.
- Readiness is not a repair operation. After dependency loss, restore PostgreSQL
  and Redis, restart Node explicitly, then reauthenticate; old short-lived
  Sessions cannot establish authority after reconciliation. The Node only resets
  its own presence namespace and never rewrites stored `SUSPENDED`. No app
  component performs startup schema DDL or provisions machine credentials.

The [source handoff](agent-registry-nodes-communication-spec-v3.md#75-mvp-03a-minimum-node-handoff)
and [Docker handoff](../docker.md#mvp-03b-node-composition-handoff) remain the
authoritative behavior and deployment boundaries.

The standalone native enrollment pilot and Node HTTP both default to host port
8001. To run them together, set `LIGHTHOUSE_ENROLLMENT_PORT` to the same unused port
(such as 50051) in both the native Backend and Tauri process environments. Leave
Node HTTP on 8001.

## Reproduce on KEVEN

With Python 3.15 and the locked requirements available, generate native bindings
as in the [enrollment pilot](mvp-02b-native-enrollment.md). From the isolated
checkout, build two clearly named synthetic-test images:

```powershell
wsl -d Ubuntu-22.04 --cd "$PWD" --exec docker build -t lighthouse-dot-mvp03b:test -f docker/backend/Dockerfile .
wsl -d Ubuntu-22.04 --cd "$PWD" --exec docker build -t lighthouse-dot-mvp03b-postgres:test -f docker/postgres/Dockerfile .
python -m tools.verify_node_pilot --wsl Ubuntu-22.04 --image lighthouse-dot-mvp03b:test --postgres-image lighthouse-dot-mvp03b-postgres:test
python -m tools.verify_node_pilot --wsl Ubuntu-22.04 --image lighthouse-dot-mvp03b:test --postgres-image lighthouse-dot-mvp03b-postgres:test --host-loopback-only
```

The runner uses a generated project, fixtures and ports, verifies isolation before
creating resources, and checks teardown. It does not run Caddy/OpenBao or start a
frontend. Expected checks cover explicit startup, HTTPS and official SDK
initialization with a programmatically issued Session, one-current Session and
single-use proof, a real 15-second heartbeat and 60-second expiry, independent
Backend-down operation, PostgreSQL outage with Redis alive, restore and explicit
reconciliation, and static network isolation checks. The separate host-only command above enables the approved overlay and verifies actual loopback TLS without repeating timing or outages. It uses synthetic keys only.
No result from this fixture establishes Codex/Dot/Claude host delivery or an
Owner deployment acceptance.
