# Pass 4 verification and remaining acceptance

## Scope and baseline

Implementation baseline: `8c962cd88dcf9174e523f1289b734ed47c6e2a98`, merged Pass 3
(PR 65, implementation `a6aed4a164c5979cb126db91d4cdb52b2fe3f9d2`). Prior Pass 1/2
PRs 63/64 and independent-review receipts were checked as merged before work.
No archive was consulted/modified. No new dependency, domain/service, migration,
frontend transport, Agent Registry/authentication, Role or messaging functionality.

Craig approved a **separate Caddy ingress bridge** on 2026-11-30 after actual
Engine 29 internal-only publication failed. Compose now retains the internal
backend/Caddy proxy network and adds Caddy-only ingress. This is an explicit
exception to the original internal-only membership, not an enforced egress deny.
Craig selected **DESKTOP-J7TMJP7 / Windows 10**, and explicitly deferred discussion
of LAN addresses/hostnames and source-IP/CIDR scope. Host changes were not made.

**Status: implementation candidate, distributed acceptance incomplete.** The PR
records the exact final checked/reviewed SHA and full modified-file inventory.
This document does not embed its own commit hash or claim a self-verifying receipt.

## Environment and commands

KEVEN: Windows 11 Pro build 26200, WSL2 Ubuntu 22.04 in NAT mode, Docker Engine
29.0.0, Compose 2.40.3. Wi-Fi was Public; no profile/address/firewall/WSL/router,
portproxy or system startup changes. No port on the Windows LAN was activated.
The observed adapter addresses were not treated as approved deployment targets.

Python **3.15.1** on Windows and actual Linux. Locked versions: Pydantic 2.14.4,
FastAPI 0.165.0, Uvicorn 0.55.0, SQLAlchemy 2.1.9, Alembic 1.20.1,
Psycopg/psycopg-binary 3.3.9. Actual PostgreSQL **17.12**, OpenBao **2.7.3**.
Node **24.13.0**, npm **11.8.0**, Rust/cargo **1.93.0**. No CI system exists.

Separate disposable Compose project `lighthouse_pass4_test_20261130`, fresh PG,
Raft, audit and Caddy-log named volumes; no Owner data/real GitHub tokens.
Secrets/config were private Linux-host files. Test-only initialization was 3-of-5,
with manual unseal and restricted AppRole; recovery shares remained solely in
the private operator process memory, never container files/logs or test fixtures.
Backend verification received only the public Bao CA and restricted AppRole files;
the TLS client received synthetic leaf keys and public trust. CA signing keys
never entered any container.

The root/development verification commands remain in the
[verification contract](__ai__.md#verification-contract). Actual commands included:

```text
python -m pip check
python -m unittest tests.caddy.deployment_checks tests.test_runtime_configuration -q
docker build -f tests/linux.Dockerfile -t lighthouse-verification:pass4 .
python -W error::ResourceWarning -m tests.verify_linux
python -W error::ResourceWarning -m unittest tests.caddy.proxy_checks -v
npm ci --no-audit --no-fund
npm test
npm run build
npm ls --depth=0
cargo check --locked
git diff --check
```

The full Linux verification runs on disposable DB/vault networks with the private
test env file, CA/AppRole file mounts, exact `LIGHTHOUSE_CHECKED_COMMIT`, readonly
root/tmpfs and uid/gid 10001. The [Caddy fixture](../../tests/caddy/README.md) runs
separately with actual Caddy and an isolated observer, no host publications.
Its synthetic keys/public trust are not real machine enrollments. A separate
full-Compose run uses actual backend/PG/Bao and only loopback test publications
(8001 backend, 18443 Caddy) to preserve the ordinary Owner preview on 8000.

## Results

| Check | Actual result / evidence limit |
| --- | --- |
| Full Linux backend/PG/Bao | 244 tests passed, zero failures/errors/skips; actual TLS vault and PG17, not storage fakes |
| Windows focused runtime/preflight | 16 passed (8 existing runtime checks and 8 structural checks); not a full Windows PG suite |
| Actual Caddy TLS/admission | 8 passed; real handshake, independently observed upstream admission |
| Frontend | Fresh exact-lock install; 159 tests / 9 files passed; typecheck/Vite build passed; clean npm dependency listing |
| Rust/Tauri | `cargo check --locked` passed; shell/config/locks unchanged |
| Images | Actual backend/Caddy/test image builds passed; no production source bind or CA/client private keys in Caddy |
| Caddy configuration | Actual nonroot validate/start/reload succeeded with readonly/cap-drop/no-new-privileges and specified mounts |
| Native desktop | Existing Tauri shell with candidate frontend at 1420 and disposable PG backend at 8000: Project/account details, backend-unavailable display and Retry recovery observed |
| Owner preview restoration | Original backend/frontend relaunched; original Project visible; original SQLite preview SHA256 identical before/after; no Save or protected credential inspection |

Initial synthetic fixture mistakes were corrected before evidence was accepted:
client key readability had to be proved before interpreting TLS failures;
preflight includes storage-network intersection/unapproved-mount regressions;
the Linux test-image context explicitly includes docker/caddy. Independent review
identified the latter two gaps, now fixed. No failing test was weakened/removed.
Frontend junction-based npm output was replaced with a separate clean exact-lock
install and test/build, leaving the shared dependency directory unchanged.

### TLS, routes, logs and revocation

- Actual selected binary: standard Caddy **2.11.9**, pinned image digest
  `sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0`.
  Official image labels, standard modules and Apache-2.0 LICENSE inspected.
- Valid individual A/B succeeded under TLS 1.2 and 1.3. TLS 1.0/1.1 attempts
  received protocol-version alerts. HTTP/2 returned protocol 2 / HTTP 200.
- Missing, untrusted, self-signed, expired, wrong-EKU and non-allowlisted clients
  failed; zero observer requests. Bad-chain/time/usage leaves were deliberately
  in the allowlist, proving CA/validity/usage checks remain independent.
- Same key/subject with different signed leaf was rejected without enrollment.
  Wrong server CA/name failed verification; mismatched HTTP Host returned 421.
- Only the two exact bare health GETs reached upstream. Case/encoding/dots/slashes,
  queries, absolute-form, credentials/API/unknown routes and non-GET methods were
  rejected with zero upstream requests. Actual backend through Caddy returned
  200 for health and 404 for credential/API/query examples.
- Observer confirmed Authorization/Cookie/Origin/CSRF, identity and all forwarding
  headers removed; upstream Host was 127.0.0.1. Existing backend API security tests
  remained intact; Uvicorn proxy-header processing is explicitly disabled.
- Malformed leaf configuration made validation/forced reload fail; prior A/B
  admission remained active. After correction/removal of A and forced reload,
  A was rejected and B succeeded. Empty allowlist rejected both. Enrolling new
  A accepted the replacement while the old leaf remained rejected; B still worked.
- TLS session reuse attempts also rejected revoked A. **Successful resumption was
  not demonstrated**: selected Caddy disables session tickets with client_auth,
  and observed TLS1.2/1.3 controls had no resumable ticket/session ID. Established
  connections require restart for urgent cutoff; see operator guidance.
- All retained runtime/access logs were checked with synthetic header/body/query/
  path/Host canaries, including upstream outage/502 and Host/421 failures: zero
  canary matches. Successful leaf SHA256 fingerprints matched DER certificates.
  Raw headers, URI, Host and TLS objects were absent; paths were safe literals or
  `[rejected]`. No real token, private key or certificate contents were logged.

### Topology, publication and persistence

Before the exception, HostConfig requested loopback 18443, but network port
mapping was null, `docker port` empty and no host listener existed; Windows
connection failed although Caddy listened internally. After adding approved
ingress, `docker port` reported **127.0.0.1:18443** and a verified Windows
Python TLS request reached actual backend readiness with HTTP 200. This is
**Windows loopback-to-WSL proof, not LAN or second-machine proof**.

Actual network inspection showed Caddy alone on ingress, Caddy/backend alone on
proxy, db/backend on database, Bao/backend on secrets (plus the temporary manual
test operator during custody checks). Caddy had no DB/secrets/outbound membership.
After ingress was added, direct TCP probes from Caddy to actual db IP:5432 and
Bao IP:8200 failed. Backend could reach its database/vault. DB/Bao had no published
ports. Docker/host administrators can alter networks and remain trusted.

Actual runtime: Caddy uid/gid10002, readonly root, all capabilities dropped,
no extra capabilities/privilege, no-new-privileges, 256 MiB memory/swap cap and
128 pids. Only allowed TLS/public files, public leaf directory and log volume
mounted; no Docker socket. Base-mode recreation used image-packaged Caddyfile
and backend source; the development source mount was tested separately.

Synthetic account, Project, binding UUIDs and protected access/refresh pair
were read back unchanged after Caddy/backend/PG/Bao restart and container
recreation, using the same named volumes. After vault restart, metadata/liveness/
DB readiness stayed 200 while `/health/credentials` returned 503. Manual
shares 1/2/3 were required again; protected-pair readback then succeeded. No
persistent volume was destroyed, database reset or vault reinitialized.

## Remaining operational acceptance

The following are **not performed and not implied by this PR**:

- Final approved KEVEN LAN name/address, port and DESKTOP-J7TMJP7 source-IP scope.
- Owner-applied Windows/Hyper-V firewall, any necessary WSL exposure changes and
  actual allowed-source/unauthorized-source verification. Current WSL is NAT.
- Real Owner server/client CA custody and actual Windows-10 client-side key/CSR
  enrollment. Test CAs/central synthetic keys are not live credentials.
- Actual second-machine positive/negative mTLS, leaf revocation/replacement,
  exact routes and rejection of direct backend/PG/Bao access.
- Actual Windows-host/WSL restart with retained final custody, manual vault
  unseal, desktop recovery and repeated second-machine checks.
- Final Owner OpenBao initialization/custody acceptance and live GitHub regression
  against that deployment. Synthetic provider/security tests prove no live grant.

Independent review covers the complete final code, configuration, tests and
operator boundaries; its exact head/disposition is recorded in the PR. The PR
remains draft until the applicable distributed acceptance gates are resolved.
Craig retains merge and operational acceptance authority. Stop at this milestone;
no successor agent/communication work is authorized.
