# Private LAN HTTPS and machine certificates

## Deployment status and Owner gates

Pass 4 supplies the standard Caddy image/configuration, restricted health proxy,
manual PKI procedures and disposable integration tests. The Owner applied the approved host setup,
issued separate server/client CAs and enrolled one real Windows client. Physical
health, route, direct-port, missing-certificate and revocation/restart checks,
plus permanent vault/native GitHub recovery, are recorded in the
[acceptance evidence](caddy-pass4-verification.md). Craig retains final operational
acceptance and merge authority.

There is a verified conflict in the requested topology: on Docker Engine 29,
publishing a container attached only to an `internal: true` network creates no
host listener. The readonly [preflight](../../docker/caddy/check_deployment.py)
rejects that shape before an operator treats a successful Compose start as working
ingress.

**Owner-approved exception (2026-11-30):** a separate, ordinary `ingress` bridge
joined only by Caddy, in addition to its internal `proxy` network. Backend retains
`proxy/database/secrets/outbound`; Caddy would still have no database, vault or
backend-outbound membership. An ordinary ingress bridge also supplies routing
capability: it is not an enforced no-egress network. This exception is implemented
in Compose. Do not use host networking, wildcard binds, portproxy,
container-driven firewall/iptables workarounds or external storage networks to
repair the Docker topology. Owner-approved manual host firewall setup is separate.

The Owner selected the explicit server IPv4, private DNS name, TCP port and one
permitted client IPv4, then applied Private-profile Windows/Hyper-V rules and WSL
mirrored networking. The addresses remain DHCP assignments: the Starlink router
does not supply reservations. Check both actual addresses before each start/test;
stop and obtain a reviewed binding/firewall/hosts update if either changes. No
address discovery, wildcard fallback or router change is authorized. Bindings,
certificate material and operator receipts remain outside Git.

Physical and isolated invalid-client coverage have different limits, documented
in the evidence. A filtered phone trace established Windows virtual-switch drops,
without attribution to a named firewall rule. Windows/WSL restart observations
and the permanent-stack restart are recorded separately. The permanent Owner
vault was initialized privately with the approved 3-of-5 paper custody; see
[OpenBao](openbao.md). Do not infer Agent identity or future application access
from these health-only results.

## Image, process and network boundaries

Official standard **Caddy 2.11.9-alpine**:

`caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0`

The [official image source](https://github.com/caddyserver/caddy-docker) and
[tagged source/license](https://github.com/caddyserver/caddy/tree/v2.11.9) identify
the standard distribution, **Apache-2.0**, without custom plugins, subscriptions
or a cloud service. Actual image labels, binary version/modules and LICENSE were
inspected. The Dockerfile only adds uid/gid 10002, protected directories and the
reviewed Caddyfile; it uses the vendor binary. Never select `latest` or build a
custom module bundle. Updates require review, new version/digest and TLS,
revocation, route/log, network and native regression evidence.

| Service | Networks | Host publication |
| --- | --- | --- |
| Caddy | `proxy` (internal), `ingress` (ordinary bridge) | One explicit private address/TCP port from the approved external binding |
| Backend | `proxy`, `database`, `secrets`, `outbound` | `127.0.0.1:8000` only |
| Migrate | `database` | None |
| PostgreSQL | `database`, internal | None |
| OpenBao | `secrets`, internal | None |

Caddy runs nonroot, readonly, all capabilities dropped, no-new-privileges, 256 MiB
memory/no container swap, one CPU and 128 pids. Private tmpfs supplies `/run/caddy`,
`/data` and `/config`; no vendor anonymous volumes retain TLS configuration.
The admin API is a private Unix socket, never TCP. No source bind exists in base
deployment; `compose.dev.yaml` alone mounts the reviewed Caddyfile for development.
The only secrets are its server chain/key and the **public** client CA certificate.
The leaf directory is readonly; logs have separate named persistent storage.

TLS 1.2/1.3 and HTTP/1.1/2 are enabled. No HTTP/UDP/HTTP3, public ACME, automatic
HTTPS, automatic issuance, OCSP dependency, VPN, router forwarding or UPnP.
Configured names are not discovered automatically. DNS failure does not fall back
to another server. Docker/host administrators remain trusted.

## Agent Registry Pass 3 candidate

The base configuration remains health-only. The explicitly selected
[Compose override](../../compose.runtime.yaml) uses the separate
[Runtime Caddyfile](../../docker/caddy/Caddyfile.runtime) and starts one backend
process supervising 8000 (Owner) and 8001 (Runtime). Do not add this override to
the running installation. See the [approved route and custody design](agent-registry-pass3-design.md#machine-pki-proxy-identity-and-route-contract).
No live health, enrollment, credential, firewall or deployment approval follows
from structural or disposable tests.

For a named candidate with a synthetic-only environment, resolve the two Compose
files and pipe the JSON to the local structural checker with
`--runtime-candidate`. This checks identical Caddy LAN/loopback destination ports,
continued Owner-only loopback publication, that 8001 and storage remain unpublished,
and that the proxy key never reaches the backend. It does not change network
settings or replace a real TLS proof. The backend receives the public Machine CA
and exact public Caddy client leaf; Caddy alone mounts the corresponding key. The
candidate uses the configured LAN HTTPS authority for signing and verified
loopback Caddy transport, never an alternate localhost signing origin.

## Exact remote HTTP surface

Only these bare, case-sensitive request targets pass, after mandatory mTLS:

- `GET /health/live`: process responsiveness, no database/vault/provider access.
- `GET /health/ready`: PostgreSQL 17 and exact Alembic head, sanitized/no-store.

All methods/targets outside that pair are rejected before proxying. This includes
`HEAD`, queries, alternate casing, percent encoding, dot/duplicate-slash paths,
absolute-form targets, `/health/credentials`, `/api/*`, GitHub/CSRF/device-flow,
Project/account data, unknown paths and mutations. Caddy compares `orig_uri`;
ordinary path matchers normalize/case-fold and would widen this boundary.
Successful readiness does not prove credentials, GitHub authorization or agents.

Caddy strips **all** caller headers before constructing the upstream request,
sets Host `127.0.0.1`, and does not forward certificate identity. Existing backend
Host, Origin, CSRF, protected POST bounds, no-store, domain and transaction rules
are preserved. Uvicorn explicitly disables proxy headers; ambient forwarding
configuration cannot grant trust. A matching server name and HTTP Host are required.
Headers are bounded to 16 KiB; read-header/body timeouts are 5 seconds, write/idle
30 seconds. Allowed request bodies are capped at 4 KiB; upstream dial is 3 seconds,
response-header/read 20 seconds, write 5 seconds. These bounds do not establish
hard cancellation of admitted backend work.

The native Tauri client remains unchanged at **http://127.0.0.1:8000**, with the
existing CSP, Origin/CSRF flow and Vite port 1420. It does not use LAN Caddy, a
client certificate or a remotely widened browser policy. Remote desktop
administration is not implemented.

## Manual PKI and custody

Use two separate Owner-controlled issuers: a server CA for KEVEN's HTTPS server,
and a client issuing CA for individually enrolled machines. Never trust a public
client CA or reuse the OpenBao issuer as client identity authority. CA signing
keys stay encrypted/offline under Owner custody, outside containers, images,
Git, logs and application storage. Back them up separately with protected custody.
Only public CA certificates are distributed. The accepted Windows enrollment
uses purpose-constrained public server/client roots in CurrentUser, not
LocalMachine. Normal `certreq -accept -user` associates the signed leaf with its
existing nonexportable CNG key; the issuer must be trusted for normal acceptance.
Never force acceptance of an untrusted issuer or export the key for a tool.
No PKI API/automatic enrollment exists.

The client CA must have critical CA basicConstraints and keyCertSign/cRLSign.
Client leaves must be CA:false, digitalSignature, clientAuth, current/finite
validity, a unique serial and a documented machine identifier in SAN/subject.
Each machine gets a separate key and signed leaf. A certificate identifies only
a **machine transport credential**, never an Agent, Project Role or application
permission. No subject, fingerprint, SAN or forwarded header grants those identities.

Server leaves require CA:false, RSA digitalSignature/keyEncipherment (or the
appropriate EC usage), serverAuth and the exact approved DNS SAN, plus an IP SAN
only if approved/verified for that client. Include intermediate chains if used.
The selected Caddy enforces strict SNI/Host checking with client authentication;
prefer an explicit private DNS name. Ordinary IP-literal clients omit SNI and
must not be assumed compatible. A reviewed client hosts entry or `curl --resolve`
can avoid a DNS service dependency while keeping the approved DNS identity.
Do not disable strict SNI checking to bypass a certificate/name failure.

The following OpenSSL steps are **manual examples**, using operator-chosen paths
outside the checkout. They require existing OpenSSL; they do not install tools,
run at startup or authorize issuance. Check every output path is new. Run CA
commands only at the protected signing workstation, never with a CA key mounted
in Docker. Use separate directories and encrypted keys for the two CAs:

```sh
umask 077
# Repeat separately for server and client issuers, with different keys/subjects.
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -aes-256-cbc -out issuer.key
openssl req -new -x509 -key issuer.key -sha256 -days 3650 -out issuer.crt \
  -subj '/CN=Owner chosen Lighthouse issuer' \
  -addext 'basicConstraints=critical,CA:TRUE' \
  -addext 'keyUsage=critical,keyCertSign,cRLSign'
```

Maintain a protected issuance inventory with machine/owner, public fingerprint,
serial, SAN, issuer, expiry, enrollment/revocation times and replacement relation.
It contains no private keys. Check expiry before deployment and periodically;
renew well before expiry (for example 90-day leaves with 30-day renewal notice).
Owner chooses actual validity and custody policy; no scheduler is introduced.

### Enroll a machine

1. Owner approves the specific machine and records its intended identity.
2. **On that client machine**, generate/retain its private key and CSR under an
   owner-only directory/ACL. Never transport the private key to KEVEN or the CA.
   With existing OpenSSL, for example:

   ```sh
   umask 077
   openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out machine.key
   openssl req -new -key machine.key -out machine.csr -subj '/CN=Owner-approved-machine'
   ```

3. Transfer only the CSR to the signing workstation. Verify CSR signature,
   subject and intended machine out of band. The signer sets extensions itself;
   do not blindly copy requester-supplied CA/SAN/usage extensions. For a reviewed
   client.ext containing the approved unique SAN:

   ```text
   basicConstraints=critical,CA:FALSE
   keyUsage=critical,digitalSignature
   extendedKeyUsage=clientAuth
   subjectAltName=URI:urn:lighthouse:machine:OWNER-APPROVED-IDENTIFIER
   ```

   ```sh
   openssl req -in machine.csr -verify -noout
   openssl x509 -req -in machine.csr -CA client_ca.crt -CAkey client_ca.key \
     -CAcreateserial -sha256 -days 90 -extfile client.ext -out machine.crt
   openssl verify -CAfile client_ca.crt -purpose sslclient machine.crt
   openssl x509 -in machine.crt -noout -serial -dates -fingerprint -sha256
   ```

   Serialize manual signing access to the retained CA serial state. Owner reviews
   and records the issued public certificate. No private key is displayed.
4. Return the signed leaf/chain and public server CA to the client. Check the leaf
   matches its local key and verify server trust independently. Configure the
   chosen client TLS library to verify chain **and hostname**, send its own
   certificate/key, and never use `-k`/skip-verification flags. On Windows,
   Schannel curl does not have the same PEM-key interface as OpenSSL curl: use
   an approved local certificate-store enrollment or an already available
   Python/OpenSSL TLS client. Select/test the procedure for the actual client OS;
   do not export/centralize its key to make a tool work.
5. Copy **only its public leaf** as a single PEM into the approved stable directory
   on KEVEN, then validate and force-reload Caddy as below. CA trust alone is
   insufficient: the full signed leaf DER must be present. Same subject/key with
   a different signed certificate still requires explicit enrollment.
6. From the actual independently networked machine verify health, absence/untrusted/
   expired/unlisted denial, blocked routes and direct-service rejection. Record
   OS, address/name/port, public fingerprint and results without private material.

### Server identity and runtime permissions

Generate the server key under protected KEVEN custody, CSR to the separate server
signer, and issue using the approved DNS SAN/serverAuth profile. No CA key moves
with it. Unencrypted runtime keys are needed for unattended Caddy startup; protect
them with actual host ownership/ACL, never env variables or examples with contents.

| File/directory | Recipient | Linux host ownership/mode |
| --- | --- | --- |
| Private LAN parent | Operator/daemon only | root,0700 |
| Server certificate/chain | Caddy only | 10002:10002,0444 |
| Server private key | Caddy only | 10002:10002,0400 |
| Public client CA certificate | Caddy only | 10002:10002,0444 |
| Stable allowed directory | Caddy readonly bind | root:10002,0750 |
| Public allowed leaf files | Caddy readonly | root:10002,0440 |
| Client private keys | Their individual client only | owner-only mode/Windows ACL |
| Caddy log directory/files | Caddy/operator | 10002:10002,0700/0600 |

File-backed Compose secrets do not remap uid/gid or encrypt the host files. Verify
physical Linux permissions before startup. No root/share, AppRole, DB credential,
client private key or CA signing key may be mounted in Caddy. Protected backups
must preserve permissions; do not publish full Compose resolution or private paths.

### Revocation, replacement and CA rotation

Remove the revoked public leaf from **all files/subdirectories** in the allowlist;
the folder loader is recursive. Keep backups outside that mounted tree. Edit
contents inside the same stable directory: replacing the bound directory itself
can leave Docker observing the old inode. After changes, run from repository root
inside the Engine environment using the same private env/config files:

```sh
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" exec -T caddy \
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" exec -T caddy \
  caddy reload --address unix//run/caddy/admin.sock \
  --config /etc/caddy/Caddyfile --adapter caddyfile --force
```

`--force` is essential because the Caddyfile text may be unchanged while public
leaf files changed. A failed validation/reload retains the previous policy; it
does **not** apply a requested revocation. Confirm command success, then prove
the revoked machine fails and a separate valid machine still succeeds. If urgent
revocation cannot be confirmed, stop Caddy, correct the configuration and verify
before reopening. Empty allowlists deny everyone; never remove client_auth.

Reload does not retroactively reauthenticate an established TLS connection. For
urgent cutoff, restart Caddy to close existing HTTP/1.1 and HTTP/2 connections;
verify the old client cannot reconnect. This briefly interrupts remote health
access but does not affect the loopback desktop. Selected Caddy 2.11.9 disables
TLS session tickets when client_auth is configured, so tested session reuse
attempts performed a full handshake. Successful resumption was not demonstrated.
Recheck upstream behavior and this revocation boundary at every version update.

Replace client keys on their own machines; enroll a new leaf, verify it, then
remove the old leaf and force-reload/restart as appropriate. Expired leaves remain
rejected even if still listed. For a compromised client issuer, revoke its trust
and old leaves, recreate Caddy, and re-enroll individually under a new issuer;
do not trust every certificate from the replacement CA automatically. Planned CA
rotation may temporarily trust both public issuers while explicit leaves migrate;
remove the old issuer/leafs after verification. Client roots for the server CA
rotate independently. Never silently accept an untrusted/expired certificate.

Atomic replacement of a bound server key/cert or client-CA file requires container
**recreation**, not merely reload: file binds can retain the old inode. Validate
candidate matching chain/key/expiry on the signing/host side, update protected
files and `up -d --no-deps --force-recreate caddy`, then verify actual served leaf
and client outcomes. Retain rollback public identity records outside allowlist.

## Compose and Owner-controlled host proposal

Copy [.env.example](../../.env.example) privately. Required new fields are the
versioned Caddy image, explicit private bind address, approved LAN name/port,
server cert/key paths, public client-CA path and stable public leaf directory.
Blank address/name are intentional: there is no wildcard/default LAN binding.
Use the Owner-approved addressing policy. This host retains DHCP because the
router lacks reservations. Manually verify server and client addresses before
starting; changed assignments require a reviewed update to all corresponding
bindings, firewall scopes and client name mappings. No automatic discovery or fallback.
The internal upstream defaults to `backend:8000` only.

```sh
docker build -f docker/caddy/Dockerfile -t lighthouse-caddy:2.11.9-pass4 .
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" config --quiet
# Pipe private resolution directly into the readonly checker; never tee/save/log it.
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" config --format json \
  | python3 docker/caddy/check_deployment.py
```

The checker rejects internal-only ingress, wildcard/storage exposure and
unapproved proxy mounts; it is not a complete arbitrary-Compose security audit.
The separate ingress bridge is approved. After an approved concrete host proposal,
run the reviewed normal Compose up,
inspect `docker port`, the actual Engine listener and actual LAN accessibility.
Only Caddy may have the new LAN publication. A localhost/container success is not
remote evidence. Keep backend 127.0.0.1:8000 and DB/Bao unpublished.

The accepted host setup uses Windows 11 Pro build 26200, WSL2 Ubuntu 22.04 mirrored
networking, Docker Engine 29.0.0/Compose 2.40.3 and a **Private** home Wi-Fi profile.
The Owner applied reviewed private host instructions, preserving existing WSL
resource settings and the prior configuration for rollback. The repository does
not apply these changes. No `netsh portproxy`, router change or startup task is used.

For an approved **Private** interface, the Owner's narrowly scoped rule should
allow inbound TCP to the chosen local IPv4/8443 only from the approved client
IPs/CIDR. Do not enable broad Public-profile access or change network category
without Owner review. Inspect first in an elevated PowerShell, then substitute
only the separately approved concrete values:

```powershell
Get-NetConnectionProfile
Get-NetIPAddress -AddressFamily IPv4
Get-NetFirewallRule -Name 'Lighthouse-LAN-mTLS' -ErrorAction SilentlyContinue
# Proposal only; Owner applies after approving interface/address/source scope.
New-NetFirewallRule -Name 'Lighthouse-LAN-mTLS' -DisplayName 'Lighthouse LAN mTLS' -Direction Inbound `
  -Action Allow -Protocol TCP -Profile Private -LocalAddress '<approved LAN IPv4>' `
  -LocalPort 8443 -RemoteAddress '<approved client IP or CIDR>'
Get-NetFirewallRule -Name 'Lighthouse-LAN-mTLS' | Format-List Enabled,Profile,Direction,Action
Get-NetFirewallRule -Name 'Lighthouse-LAN-mTLS' | Get-NetFirewallPortFilter
Get-NetFirewallRule -Name 'Lighthouse-LAN-mTLS' | Get-NetFirewallAddressFilter
```

For a separately approved mirrored WSL configuration, review effective Hyper-V
firewall state too; Windows Firewall alone may not suffice. A scoped allow rule is:

```powershell
Get-NetFirewallHyperVVMSetting -Name '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}'
New-NetFirewallHyperVRule -Name 'Lighthouse-LAN-mTLS' -DisplayName 'Lighthouse LAN mTLS' `
  -Direction Inbound -Action Allow -Protocol TCP -Profiles Private `
  -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' `
  -LocalAddresses '<approved LAN IPv4>' -LocalPorts 8443 `
  -RemoteAddresses '<approved client IP or CIDR>'
Get-NetFirewallHyperVRule -Name 'Lighthouse-LAN-mTLS' | Format-List
```

An allow rule alone does not narrow an existing Hyper-V default Allow policy.
On the accepted host the Owner retained those global defaults and added priority-0
blocks scoped to the selected IPv4/TCP port: the complement of the permitted IPv4
source, and all non-Private profiles. The server has no IPv6 publication. Review
the effective rule priorities and actual packets; host loopback exemptions are
not an unauthorized physical-client test. Do not broaden defaults or disable a
firewall to obtain connectivity.

Owner verifies effective profiles/rules and an actual unauthorized-source rejection.
For rollback, stop Caddy first. Follow the privately reviewed host rollback to
restore the saved WSL configuration before removing its compensating port blocks;
restore the previous profile only when the original interface/network still match.
Remove only the deployment's verified rules by exact name. After those checks,
the rule-removal portion is:

```powershell
Remove-NetFirewallRule -Name 'Lighthouse-LAN-mTLS'
Remove-NetFirewallHyperVRule -Name 'Lighthouse-LAN-mTLS'
Remove-NetFirewallHyperVRule -Name 'Lighthouse-LAN-mTLS-BlockOtherSources'
Remove-NetFirewallHyperVRule -Name 'Lighthouse-LAN-mTLS-BlockNonPrivate'
```

These are templates, not authorization to change another host. The accepted
host's exact values, prior state, applied rules and rollback remain private.

## Logging, restart and recovery

Access logs record timestamp, source address, method/status, safe approved path
or `[rejected]`, TLS version and public SHA256 leaf fingerprint. The raw target,
Host, all request/response headers and full TLS object are removed from **both**
access and runtime logging. No Authorization, cookies, arbitrary identity headers,
queries, bodies or raw rejected paths are retained. Upstream failure uses a generic
body. No certificate/key/token contents are logged. Fingerprints are machine
transport diagnostics only. Avoid debug/trace logging or dumping active config.

`caddy_logs` retains access data across containers, private 0700/0600, rotating at
10 MiB with five rolled files/30-day age cap (active file is additional). Runtime
Docker local logging rotates 10 MiB/five files. Restrict log collection to the
operator, inspect both streams with synthetic canaries, and include retention/
permissions in backup review. Rotation bounds storage, not an audit guarantee.

`unless-stopped` restarts Caddy when the Engine is available; it does not start
Windows/WSL or unseal Bao. `restart caddy` reloads its retained identity/allowlist;
backend restart does not require Caddy or alter desktop transport. PostgreSQL,
Raft, audit and Caddy log volumes persist. Never use `down -v`, volume pruning,
database reset or vault reinitialization as recovery. Existing coordinated
[PG/Bao backup and restore](openbao.md#coordinated-backup-and-restore) remains authoritative.
Back up protected CA custody/keys and public enrollment inventory separately.

After host/WSL restart: start the approved Engine/WSL environment, run the reviewed
normal Compose up, inspect actual mappings/Host/firewall, confirm process/DB
readiness and metadata, manually unseal Bao under retained custody, confirm
credential readiness and native desktop recovery, then repeat valid/revoked-client
and route/direct-access checks from the second machine. Do not infer this from
container-only restarts. No autostart task or automatic unseal is introduced.

## Verification boundaries

[Pass 4 evidence](caddy-pass4-verification.md) records actual results and remaining
gates. Run the complete existing backend/PG/Bao, frontend/build and locked Rust
checks in the [verification contract](__ai__.md#verification-contract), without
weakening tests or substituting fakes for actual storage.

The separate Caddy suite uses real Caddy TLS and a test-only observer to establish
zero upstream admission for rejected routes/certificates. Host OpenSSL generates
only synthetic short-lived fixtures. The [fixture instructions](../../tests/caddy/README.md)
give the complete isolated container commands:

```sh
sh tests/caddy_certificates.sh /absolute/new/private/disposable-test-directory
# In the isolated test client, configure the explicit Caddy/observer names, port
# and leaf-only/public-trust directory, then:
python -W error::ResourceWarning -m unittest tests.caddy.proxy_checks -v
python -m unittest tests.caddy.deployment_checks -v
```

The generator is never production enrollment. Synthetic client keys on the test
host are an administrative test exception, never real machine custody. Its CA
keys are outside Docker; only leaf keys/public trust reach the client fixture.
Use new paths and separate project/data; preserve named volumes in this increment.
These container checks do not establish second-machine, firewall, native GUI,
live GitHub, host-reboot or production acceptance. Record those separately.

References: [Caddy client authentication/leaf verifier](https://caddyserver.com/docs/caddyfile/directives/tls),
[path matching](https://caddyserver.com/docs/caddyfile/matchers#path),
[forced reload](https://caddyserver.com/docs/command-line#caddy-reload),
[access filters](https://caddyserver.com/docs/caddyfile/directives/log),
[selected TLS implementation](https://github.com/caddyserver/caddy/blob/v2.11.9/modules/caddytls/connpolicy.go),
[Docker internal-only publication discussion](https://github.com/moby/moby/discussions/53256),
[WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking),
[WSL configuration](https://learn.microsoft.com/en-us/windows/wsl/wsl-config).
