# OpenBao operations

> **Prior Owner deployment only.** Craig selected the
> [encrypted local credential store](credential-storage.md) for MVP on 2026-12-07.
> This guide and earlier evidence describe the existing vault; they do not impose
> an MVP vault/unseal requirement or authorize migration/deletion of its data.
> Commands below refer to the earlier deployment configuration, not the replacement
> MVP Compose stack. Do not apply them as instructions for the new store.

## Architecture and evaluated release

Official **OpenBao 2.7.3**, source revision
`0439ef5812538733afb277b4445a54706edc1db7`, released 2026-11-19:

`ghcr.io/openbao/openbao:2.7.3@sha256:ba4b133eb9586630024e71a617e66f37f29cc3534cdd46a6233e098ceded8dc9`

Source/image license: **MPL-2.0**, no mandatory subscription or cloud dependency.
See [official images](https://openbao.org/docs/install/),
[release notes](https://openbao.org/community/release-notes/2-7-0/) and
[tagged source/license](https://github.com/openbao/openbao/tree/v2.7.3).
Update through a reviewed version/digest change and disposable lifecycle/restore
verification. Never use `latest`. The thin image overrides the vendor dev-server
default with explicit `/usr/bin/bao server -config=/openbao/config/server.hcl`.

[Integrated Raft](https://openbao.org/docs/configuration/storage/raft/) stores at
`/openbao/file`, node `lighthouse-1`, API `https://openbao:8200`, cluster
`https://openbao:8201`. This single-node deployment is persistent, **not HA**.
Named data/audit volumes are separate, uid 100/gid 1000, directories 0700, audit 0600.
Readonly root filesystem, nonroot process, no capabilities, no-new-privileges,
CPU/pid limits and 512 MiB memory apply. Equal memory/swap limits disable container
swap; verify cgroup `memory.swap.max=0` on the Engine host. OpenBao removed `mlock`
in 2.0: no obsolete `disable_mlock` or IPC_LOCK configuration.
[Upstream rationale](https://openbao.org/docs/rfcs/mlock-removal/).

The internal `database` network connects db/migrate/backend; internal `secrets`
connects openbao/backend; only backend joins `outbound`. DB and vault share no
network. Vault API/cluster have no host publication. Native desktop uses the
loopback backend. Docker/host administrators remain trusted; this does not protect
against a compromised host or privileged daemon administrator.

## TLS and protected files

Use an operator-managed CA and server leaf SAN `DNS:openbao`, serverAuth, appropriate
basicConstraints and critical keyUsage (CA keyCertSign/cRLSign; RSA leaf
digitalSignature/keyEncipherment). Python 3.15 strict verification rejects incomplete
CA profiles. Monitor expiry and renew before it. Backend verifies CA and hostname,
TLS 1.2+, without redirects or insecure flags. CA private signing key is operator-only,
never in any container/image. No private key/certificate contents appear in examples.

| Protected file | Recipient | Physical host permissions |
| --- | --- | --- |
| CA certificate | backend/vault/operator |0444 within private parent0700 |
| Server certificate | vault |100:1000,0444 |
| Server private key | vault only |100:1000,0400 |
| `backend/role-id` | backend only |10001:10001,0400 |
| `backend/secret-id` | backend only |10001:10001,0400 |

Compose secrets are readonly file binds, not encrypted Swarm secrets. Keep all files
outside Git/build contexts in host-private parents 0700; verify actual ownership.
Create empty protected identity files before first startup: metadata works, credential
capability is unavailable. Bootstrap later replaces them. DB passwords retain the
[separate role files](docker.md#private-bootstrap-configuration); they do not move
into an application vault that itself needs bootstrap configuration.

Copy [.env.example](../../.env.example) privately and select absolute file paths.
No secret contents are environment variables. App client ID/slug are public.
The retired Windows-only credential_namespace factory argument and
LIGHTHOUSE_CREDENTIAL_NAMESPACE setting are removed; public wire contracts and
the CredentialStore Protocol are unchanged.
RuntimeSettings locates files without reading GitHub credentials. Partial/invalid
vault configuration does not prevent metadata startup. Native Python uses the same
adapter; the normal Windows desktop uses the container backend. Do not publish the
vault to support a second native backend.

For leaf rotation, validate chain/SAN/expiry, replace protected files and recreate
vault/backend to bind new inodes; manually unseal and verify capability. For CA
rotation first distribute old+new trust, replace leaf, verify clients, then remove
old trust. A simple restart may retain an old file bind. Protect/retire old keys.

## Owner approval and custody

**Craig approved and privately initialized the permanent 3-of-5 Shamir vault with
paper custody on 2026-12-01.** All five recorded shares were exercised across
separate unseals. Recovery and the initial coordinated backup were checked;
Craig reported revoking both temporary roots and closing their private consoles.
The backend recovered protected-store capability after manual unseal, and the
native app checked its saved GitHub authorization after a full stack restart.
See the [evidence and backup limits](caddy-pass4-verification.md#permanent-owner-vault-and-native-acceptance).
Disposable tests use the same threshold. It tolerates two lost shares but needs three
to unseal/recover. Use separate protected custody locations; five files on one disk
do not provide loss tolerance. Store the recovery password separately from quorum
shares. Owner selects locations and verifies retrieval. Loss of quorum makes even
valid encrypted snapshots unusable. No automatic init/unseal service exists.

The [manual console](../../docker/openbao/operator.py) is an operational tool, never
a backend component. Use a private terminal with screen/transcript recording disabled
and Docker logging **none**. Initialization displays recovery material solely for
Owner secure receipt; never run it through assistant-captured tools. Do not paste
shares/root/passwords into chat, Issues, argv, environment, images or documentation.

From repo root, with public settings/private path variables selected, start:

```sh
docker run --rm -it --log-driver none --read-only --cap-drop ALL --cap-add CHOWN \
  --security-opt no-new-privileges --user 0:0 \
  --network "${LIGHTHOUSE_COMPOSE_PROJECT}_secrets" \
  --mount "type=bind,src=$PWD/docker/openbao,dst=/ops,readonly" \
  --mount "type=bind,src=$LIGHTHOUSE_OPENBAO_CA_FILE,dst=/ca.crt,readonly" \
  --mount "type=bind,src=$LIGHTHOUSE_BACKEND_IDENTITY_DIRECTORY,dst=/bootstrap" \
  --mount "type=bind,src=$LIGHTHOUSE_BACKUP_DIRECTORY,dst=/backups" \
  --entrypoint python "$LIGHTHOUSE_IMAGE" -I /ops/operator.py \
  --ca-file /ca.crt --identity-directory /bootstrap --shares 5 --threshold 3
```

Supply explicit Owner-approved numbers only after approval. The short-lived operator
uses Python isolated mode (`-I`) so its `operator.py` filename cannot shadow the
standard-library `operator` module during startup. The operator
uses uid0 with only CAP_CHOWN to set protected bootstrap ownership; backend/vault
remain nonroot with all capabilities dropped. Operator destination directories must
be physically root-owned0700 (`sudo chown 0:0` on those two selected directories,
then `sudo chmod 700`), so traversal requires no DAC_OVERRIDE capability.
No Docker socket, DB secrets, CA key, root/share files are mounted. Host bootstrap
and backup directories must already be private 0700. Console requires a TTY, no
unattended init/unseal, disables redirects/proxies and holds authorization in memory.

New approved empty deployment sequence:

1. `initialize`: confirm approved selection/private terminal. Securely receive shares
   and temporary initial root in separate custody; acknowledge SECURED. A typo keeps
   privileged work blocked until `confirm-custody`. Nothing unseals automatically.
2. `unseal`: submit one share through the hidden prompt. Repeat manually with distinct
   shares until unsealed. No shares are retained by the console after submission.
3. Stop the backend before `bootstrap` or `rotate-identity` replaces its two identity
   files; leave it stopped until both are written. `bootstrap`: KV-v2 `lighthouse`,
   max_versions 1, restricted AppRole/policies and one
   native OpenBao `lighthouse-operator` userpass recovery identity. Choose/retain its
   recovery password separately. This is no Lighthouse human-account model.
4. Recreate backend to bind identity files. Check process/DB/credential capability;
   verify synthetic retention before using real credentials.
5. `revoke-root`: freshly checks independent operator login and recovery permission,
   then revokes current root. Delete its temporary custody copy and quit.

Keep temporary initial root in protected custody until separate recovery is verified,
so a console crash cannot strand an initialized vault. Lost init acknowledgement
before secure receipt requires stopping: an empty unbootstrapped vault may need an
Owner-approved reset, never an automatic retry/volume deletion. Partial bootstrap
requires state inspection before repeating. Native vendor CLI can inspect nonsecret
status via controlled `docker compose exec openbao bao status` (no root needed).

## Authentication and CredentialStore

[AppRole](https://openbao.org/docs/api/auth/approle/) `lighthouse-backend` requires a
finite 30-day SecretID, unlimited logins within its TTL for restarts. Recommend rotation
by day 21; track generation/expiry/accessor privately. No default policy. Renewable
service token TTL/period 15min, explicit maximum 1h; kept only in backend memory,
renewed lazily at 70%, reauthenticated at expiry/failed renewal. No background worker.

[Application policy](../../docker/openbao/github-policy.hcl): create/read/update on
`lighthouse/data/github/+`; permanent delete on `lighthouse/metadata/github/+`;
renew-self only. No enumeration, sys, policy/auth/mount administration or unrelated
paths. Exact caller UUID, four native token/expiry fields only. No account/project
metadata or duplicate identity enters [KV-v2](https://openbao.org/docs/api/secret/kv/kv-v2/).
`delete()` permanently removes metadata **and all versions**, idempotently when
absent. It does not revoke GitHub authorization. max_versions 1 limits rotated history.

`available` is an inexpensive cached hint, never proof of an individual entry.
Admitted sync route workers refresh before DB access: 5s positive/2s negative cache,
one active probe. Metadata/status/cancel/current candidates remain local. Separate
no-store `/health/credentials` reports sanitized available/503, independent of
process `/health/live` and PG/head `/health/ready`. None proves GitHub authorization.
After manual unseal, an admitted refresh restores capability without rebuilding.

Each adapter exchange shares a 3-second monotonic budget across authentication lock,
socket, TLS, headers/body and a 64KiB JSON bound. Duplicate keys, incomplete advertised
length, invalid expiry/schema and provider failures become sanitized CredentialError.
OS DNS uses host resolver bounds and cannot be forcibly cancelled by this synchronous
adapter; verify Docker resolver timeout/attempt behavior. No hard cancellation or
general supervisor is claimed. No mutation replay after lost/invalid acknowledgement:
the write may have committed. Existing caller readback/compensation, refresh CAS and
uncertain DB commit recovery remain. No PG connection spans vault HTTP.
Only actual 2.7.3 missing404 `{"errors":[]}` means None; all other operational/malformed
responses are errors, including deleted/destroyed version shapes.

## Rotation, revocation and restart

Normal rotation: stop backend, recover temporary root, retain the previous nonsecret
SecretID accessor, run `rotate-identity`, recreate backend and verify new login.
Run console `revoke-secret-id-accessor`, enter the previous nonsecret accessor and
confirm REVOKE; never supply the SecretID value. File replacement is not revocation.
Existing issued tokens remain
valid until expiry, bounded by 1h. Revoke maintenance root after verification.
Emergency compromise: stop backend; run `disable-approle` with temporary maintenance
root and confirm DISABLE. This disables `approle/`, revoking its tokens/identities;
then `bootstrap` the one AppRole again with fresh files and recreate backend.
KV entries and DB references remain independent. Verify old identity rejected/new
identity usable. Deleting a role or SecretID alone does not revoke issued tokens.

Vault restart is sealed. Compose health exit0/2 means reachable, not credential-ready;
backend starts independently and metadata remains usable. Manually submit shares,
then check credential readiness and explicit authorization through the existing UI.
For maintenance root, `recovery-start` prompts the separately held operator password,
then `recovery-share` submits one manual share at a time. Both password and quorum
are required. `recovery-login` refreshes expired operator auth while retaining the
original nonce/OTP in memory; `recovery-status` inspects progress. After console
restart/lost start acknowledgement the OTP is unavailable: explicit `recovery-login`,
`recovery-status`, `recovery-cancel` (CANCEL confirmation), then start a fresh attempt.
Never guess completion. Revoke recovered root when finished.

Since 2.6 [root recovery](https://openbao.org/docs/commands/operator/generate-root/)
requires authentication. Deprecated unauthenticated endpoints stay disabled. The
[recovery policy](../../docker/openbao/recovery-policy.hcl) grants only attempt
read/update/delete and share submission; tokens 5min/max15min. Actual 2.7 responses use
`data` envelopes, unlike older unwrapped samples. No backend root token is used.

## Audit safety

The [declarative file device](https://openbao.org/docs/configuration/audit/) preserves
sensitive-field HMAC, log_raw=false, independent protected volume, no stdout sink.
Audit metadata is itself sensitive. Check capacity before maintenance/daily during
use; proposed protected retention 30days, subject to disk/Owner needs. No automatic
rotation is built in: quiesce backend, use controlled Docker exec as vault uid100/gid1000
to rename the current protected log, then SIGHUP vault to
reopen, confirm new0600 file and successful synthetic request, archive/prune securely.
Never disable audit to bypass failure. A full/unwritable sole audit device fails vault
requests closed while metadata/DB readiness remain usable. Failure may follow a
committed write. Request audit proves an attempt; correlate response and readback
before declaring success. Do not paste full audit bodies into evidence.

## Coordinated backup and restore

Stop backend and all maintenance writers **before either backup**, keeping them
quiesced until both artifacts are verified. Otherwise reconnect between pg_dump and
snapshot can delete a reference needed by the DB dump. Use backup directory 0700,
files 0600, protected encryption/off-host custody. Record UTC window, exact images,
commit/Alembic revision, artifact sizes/SHA256 and role configuration. Shares and
recovery password are stored separately; no secret values in manifests.

For the Agent Registry MVP, both Backend and Node are writers: stop both with
the same explicit Compose overlays used at startup, and stop the manually started
Runtime adapters. Use the [assembled recovery procedure](agent_registry/mvp-04b-conversation-pilot.md#historical-restoration-is-a-separate-manual-rehearsal)
before resuming restored Runtime participation. Redis is replaceable and is not
part of the coordinated persistent backup.

Run the following backup block in a controlled **root operator shell** (for example,
`sudo -i`). Reselect absolute configuration and backup path variables in that shell;
do not rely on inherited environment. Root-owned0700 backup redirection requires
that authority. Do not broaden directory permissions.

```sh
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" stop backend
umask 077
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-acl' \
  > "$LIGHTHOUSE_BACKUP_DIRECTORY/lighthousedb.dump"
```

This controlled DB-container socket administration passes no password in argv.
In the private operator console with recovered maintenance root, run
`snapshot /backups/vault.snapshot`: supported Raft API, exclusive protected file and
SHA256 receipt. Bound 128MiB, socket inactivity 30s and 60s sampling deadline (one read
can overrun by its socket bound); larger deployments need reviewed limits. Validate
pg_restore --list/checksums and secure the manifest. Quarantine partial outputs,
never accept by filename alone. Revoke root/resume backend after **both** succeed.
Audit retention is separate from Raft snapshots. Never copy a live Raft/PG directory.

Restore to a **separate project/new PG/Raft/audit volumes** and controlled internal
alias `openbao-restore`. TLS leaf must include that SAN, never bypass hostname checks.
Provision PG roles first using fresh protected role files. Restore empty lighthousedb
with `pg_restore --exit-on-error --no-owner --no-acl --role=lighthouse_migrate`.
Reapply current reviewed Backend/Node grants from the Alembic revisions because
dump ACLs were excluded, including column/sequence privileges and Project DELETE
revocation. Preserve separate Admin/migration principals; verify the exact restored
head and schema. Do not use the retired three-table runtime grant set or a
role-password globals dump. If the restored schema is older, explicitly apply the
reviewed Alembic upgrades as the migration principal before starting Backend/Node.
Startup does not migrate or repair restored schemas.

Initialize/unseal a disposable replacement vault with temporary material, then use
the operator console at `https://openbao-restore:8200`. `restore-snapshot PATH`
requires explicit RESTORE confirmation and refuses the ordinary service origin.
Forced restore replaces barrier/identity with source state. Restart replacement if
needed, then manually unseal with **source** shares; replacement init keys/root are
obsolete. Use source recovery password+quorum for maintenance access, rotate/restore
AppRole and bind its CA/new identity into isolated backend. Never overwrite source.

Read restored DB references through the actual adapter and compare synthetic token
pairs **and exact expiries** privately. Verify missing-reference handling and account/
Project metadata. Revoke root; verify sealed restart/manual unseal/backend recovery.
Backup integrity is not recoverability until the separate restore resolves references.

### Current-data backup on 2026-12-01

After PR 66 merged at `18178afd8d00eda43237860e8d2c09b31fb587a7`, a new
coordinated local backup was taken with the permanent backend stopped. Unlike
the initial empty-data set, this set follows the saved Repo Account, authorization
binding and Lighthouse Project. All three application-table data sections are in
the PostgreSQL archive; the schema revision and count/UUID digests matched the
quiesced source. No real credential entry was inspected.

The 9,236-byte PostgreSQL custom archive passed its original SHA256, table-of-
contents comparison and full `pg_restore --file=/dev/null` decoding. The
31,257-byte Raft snapshot passed gzip CRC/EOF, exact member/size and embedded
data-hash checks; deliberately truncated in-memory copies were rejected. Directory
mode 0700 and artifact mode 0600, root ownership, passed. Detailed hashes and
operator receipts remain private, with the backup payloads outside Git.

Craig reported revoking the recovered temporary root and closing the private
console. The operator container was independently confirmed absent; the same
backend container resumed. All three health endpoints and both metadata lists
returned 200/no-store, with saved Account/Project metadata unchanged. Root
revocation is an Owner receipt, not direct inspection of the token by Codex.

This is local backup integrity evidence: no restore of this exact set,
sealed-checksum opening, additional
PostgreSQL archive encryption or off-machine custody is claimed. The encrypted
vault snapshot still requires the retained source unseal quorum for recovery.

## Acceptance boundary

Automated implementation tests use disposable volumes/databases and synthetic
tokens only. Separate Owner-assisted verification covers permanent initialization,
paper custody, manual unseal/recovery, a fresh live GitHub grant, account/Project
Save and restart recovery. Real protected values were not inspected by tests or
assistant tools; the normal native authorization/discovery actions verified access.
Craig retains final operational acceptance. See the
[verification contract](__ai__.md#verification-contract) and PR for actual evidence.
OpenBao itself has no LAN publication, HA, auto-unseal, Agent authentication or
generic secret API. The separate [Caddy](caddy.md) listener exposes health only.
