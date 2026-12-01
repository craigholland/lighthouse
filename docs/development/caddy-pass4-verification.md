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
Craig selected a real Windows 10 client, then approved the concrete private
server/client binding and manual host changes. The original isolated results and
subsequent physical acceptance are distinguished below; machine configuration,
certificate files/fingerprints and operator receipts remain private.

**Status: implementation candidate, distributed acceptance incomplete.** The PR
records the exact final checked/reviewed SHA and full modified-file inventory.
This document does not embed its own commit hash or claim a self-verifying receipt.

## Initial isolated environment and commands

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

## Physical acceptance on 2026-12-01

The Owner applied the reviewed Private-profile Windows/Hyper-V rules and WSL
mirrored mode, preserving existing resource settings and rollback state. The
original Hyper-V global defaults remain unchanged. Additional port-scoped blocks
exclude other IPv4 sources and non-Private profiles. Addresses remain DHCP under
the approved manual-check policy; no reservation, static assignment, router
change, portproxy or autostart task was introduced.

The Owner issued separate purpose-constrained server/client CAs using encrypted
RSA-3072 signing keys outside Docker. Public roots and the client leaf were
returned by copy/paste; the Windows client key remained nonexportable in its
CurrentUser CNG provider. Normal certificate acceptance, matching-key signature
verification and nonexport policy checks succeeded. Encrypted CA-key copies were
byte-verified in protected Windows custody outside the WSL VHD; this is still the
same physical host, not an off-machine disaster backup.

The same isolated Compose project/data/images were used with the approved LAN
binding and actual Owner PKI. Its backend stayed on test-only loopback 8001 to
preserve the ordinary preview on 8000. This exception is not a change to the
production 8000 contract. The verification vault is currently sealed; process/DB
health succeeds while credential readiness is unavailable. This is not the final
Owner vault or a live GitHub credential acceptance run.

| Physical check | Result and evidence boundary |
| --- | --- |
| Valid Windows client | Normal server trust/name checks and an explicitly selected real client certificate succeeded over TLS 1.2; both bare health GETs returned 200/no-store. Independent Caddy records matched the actual permitted source and full client-leaf fingerprint. |
| Restricted requests | Credentials, Projects API, queried health, POST health and HEAD health returned 404/no-store. Caddy recorded five `[rejected]` paths without raw target/headers; all seven initial records matched the same client. Remaining named routes are covered by actual isolated proxy tests, not yet an exhaustive physical route matrix. |
| Direct ports | The real client reached only Caddy's selected port; backend 8000, test backend 8001, PostgreSQL 5432 and Bao 8200/8201 were unreachable under bounded TCP probes. |
| Missing client certificate | An empty manual certificate collection produced `WebException: SecureChannelFailure`, with no HTTP response, timeout or reported trust failure. No Caddy HTTP access record was admitted. The prior valid-client result and unchanged deployment corroborate rejection; INFO logs do not expose a specific TLS alert/rejection trace. |
| Untrusted physical-client attempt | A temporary self-signed clientAuth candidate failed with SecureChannelFailure before HTTP. The Owner reported exact certificate/key cleanup and unchanged CurrentUser Root. The real certificate reached both health GETs before and after; four independent Caddy records matched only that permitted real identity. Schannel may withhold an unacceptable issuer, so this does not independently isolate Caddy's CA-validation failure. |
| Real-leaf revocation | The one real public client leaf was moved outside the stable mounted allowlist directory. Validation and forced reload succeeded without restarting Caddy. The same pinned certificate then failed a fresh client connection with SecureChannelFailure; no HTTP was admitted during revocation. |
| Restoration and Caddy restart | The same public leaf was restored, validated and force-reloaded; Caddy was restarted. The client then reached both health GETs with 200/no-store. Independent records matched its source/fingerprint and new TLS 1.2 handshakes; the backend's start time was unchanged. This proves restoration, not issuance of a replacement certificate. |
| WSL restart | WSL stopped completely, then the same stack recovered with the existing configuration, images and volumes. Three synthetic table row-count/UUID digests matched; prior access-log records remained. Mirrored mode, the WSL configuration hash and server IPv4 were unchanged. Local process/DB health returned 200, credential readiness 503 with the existing initialized vault still sealed, and ordinary preview metadata remained 200. The physical client then reached both health GETs with 200/no-store; two server records independently matched its permitted source/fingerprint and fresh TLS 1.2 handshakes. This does not prove final Owner vault recovery or a Windows reboot. |
| Reverse network isolation after restart | PostgreSQL and Bao each reached the backend on their existing network as a TCP/tool positive control, then failed TCP to both Caddy's proxy and ingress addresses. No extra tools were installed. The earlier actual Caddy-to-storage rejection remains separately recorded. |
| Log privacy | Initial seven and post-restart two records contained the intended safe paths/fingerprint; raw request headers/target/Host/full TLS and response headers were absent. No successful session resumption was observed. |
| Other-source packet trace | The phone's browser attempts failed. A subsequent Owner-run, 45-second Packet Monitor capture selected only its IPv4 TCP SYN traffic on the approved HTTPS port. It recorded seven matching packet-copy drops at component 200. The saved component inventory maps that component to `VFP Extension` / `vfpext.sys` on `FSE Switch`, distinct from the inventory group named `WSL (Hyper-V firewall)`. These are Windows virtual-switch filtering drops before TLS, not merely a browser permission error. The reason is only `Invalid Packet`; the trace does not identify the named firewall rule or prove that these copies account for every failed connection. Capture stopped, its sole monitoring filter was removed, and no firewall policy changed. |

The trace contains 213 events, including seven drop events, with no reported event
loss. Only 40 bytes per packet were retained. That prefix cannot establish a TCP
checksum failure; `Invalid Packet` is not a diagnosis of malformed phone traffic.
The saved VFP counters are aggregates, not counts of the captured phone attempts.
Do not sum repeated component entries or equate them with the seven trace drops.
The configured source-scoped rules, failed phone connections and successful
permitted client are consistent with the intended isolation. Attribution to a
particular firewall rule remains unproved. Microsoft documents Packet Monitor's
[component/drop reporting](https://learn.microsoft.com/en-us/windows-server/networking/technologies/pktmon/pktmon)
and VFP's role in
[virtual-network policy](https://learn.microsoft.com/en-us/virtualization/windowscontainers/container-networking/architecture).

The real revocation run had one enrolled physical client. Separate-client
continuity, replacement leaves, expired/wrong-usage and independently untrusted
chains were verified against actual Caddy in the isolated suite; they were not
all independently reproduced by the physical Windows client. Do not merge these
different evidence levels into a claim that every live acceptance case passed.

## Remaining operational acceptance

The following are **not performed and not implied by this PR**:

- Attribution of the observed other-source VFP drops to a named firewall rule.
  The capture establishes host packet-copy drops, with the limits stated above;
  it does not establish that the source-block rule caused each connection failure.
- The remaining named physical route cases. Certificate-matrix, replacement and
  separate-client continuity evidence comes from actual isolated Caddy tests;
  the narrower physical-client results above do not reproduce every such case.
- Final Owner custody/manual vault unseal and desktop credential recovery remain
  distinct from the tested WSL/sealed-vault health recovery and physical client
  reconnection. A full Windows reboot was not tested; the brief's host/WSL restart
  coverage is the actual WSL restart, not an additional claimed Windows result.
- Final Owner OpenBao initialization/custody acceptance and live GitHub regression
  against that deployment. Synthetic provider/security tests prove no live grant.

Independent review covers the complete final code, configuration, tests and
operator boundaries; its exact head/disposition is recorded in the PR. The PR
remains draft until the applicable distributed acceptance gates are resolved.
Craig retains merge and operational acceptance authority. Stop at this milestone;
no successor agent/communication work is authorized.
