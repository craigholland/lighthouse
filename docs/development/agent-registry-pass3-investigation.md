# Pass 3 repository investigation and feasibility evidence

Date: 2026-12-02. Investigator: Codex, Lead Engineer.
Scope: [Owner handoff Stage 0/1](agent-registry-pass3-handoff.md), not implementation
or production activation. The resulting [technical design](agent-registry-pass3-design.md)
is proposed for Craig's approval.

## Baseline and source authority

GitHub reports [PR #72](https://github.com/craigholland/lighthouse/pull/72) merged at
`2026-12-02T14:17:32Z` (06:17:32 PST). The merge and current fetched development
head are `dfa83675b26e55c3177b4ef3c4b164f1782395f6`. Reviewed Pass 2 head is
`d5e59bed3899a28e99ca69ff0c4bc06a575a2834`; `git diff --quiet` confirmed the merge
has the identical source tree. The reused Codex checkout was clean before creating
`codex/agent-registry-pass3-design`. Dot's checkout was not changed.

Commands from the Codex checkout:

```powershell
git status --short
git fetch origin '+refs/heads/development:refs/remotes/origin/development'
git rev-parse origin/development
git diff --quiet d5e59bed3899a28e99ca69ff0c4bc06a575a2834 origin/development
.\.venv\Scripts\python.exe -m alembic heads
```

The migration command reported one head, `20261202_08`; the revision's actual
parent is `20261202_07`. No database was migrated or queried by these commands.
Read the current README, AGENTS, Craig Architecture/Python/planning/AI guidance,
bindings, applicable backend/frontend/development/Docker contracts, v2.3 identity
requirements and the Pass 1/2, Caddy, vault and private operator documentation.
The root `__ai__.md` referenced by an older chat instruction no longer exists;
current AGENTS explicitly directs the applicable local contracts instead.
The archive was not consulted.

The imported Owner handoff preserves its text, normalizing line endings and
trailing whitespace only. Original attachment SHA256:
`dfd5e17537aa0eeb7d113e7805e206bf8ee6b76381eb8ea4d56f6446c3eac239`.
Normalized file SHA256:
`12f3afd1cdbe296c778d8a93397f057c5616da9c0a0f5d77e240fa6be8a8b1a5`.
All 2,146 content lines match after that whitespace normalization.

## Reuse and required architectural changes

| Inspected current owner | Reuse | Necessary Pass 3 change |
| --- | --- | --- |
| [AgentRuntime](../../src/backend/domain/agent_runtime.py), [Machine](../../src/backend/domain/machine.py), [association](../../src/backend/domain/runtime_machine_association.py), [migration 08](../../migrations/versions/20261202_08_agent_registry.py) | Immutable native UID/parent/lifecycle values, real UTC Machine timestamps, independent immutable association intervals and one open association per Runtime | Add actual credentials/Sessions and a fence counter; retain historical rows. No registration-based trust inference. |
| [RegistryService](../../src/backend/services/registry_service.py) and [repository](../../src/backend/infrastructure/database/repositories/registry_repository.py) | Explicit Owner mutation/audit, global transaction advisory serialization, cascades and close-before-insert history | Extend existing transitions to all dependent credentials/Sessions; prevent enrolled reassignment bypass; recheck fresh Owner authority after waiting for Registry serialization. |
| [Owner authority](../../src/backend/services/owner_session_authority.py), [fresh verification](../../src/backend/services/owner_fresh_verification.py), [write fence](../../src/backend/services/owner_write_fence.py) | Current protected epoch, exact-byte operation grants, one-use admission and atomic completion | Reuse for Owner administration; a Runtime Session must not be treated as an Owner bearer or admitted by browser CSRF. |
| [Owner enrollment](../../src/backend/services/owner_enrollment.py), [restore fence](../../src/backend/services/owner_restore_fence.py), [operator journal](../../src/backend/infrastructure/database/repositories/owner_operator_repository.py), [runbook](owner-operator-runbook.md) | Protected external gate, measured DB identity, private operator capability, durable recovery receipt and paper authority | Reconcile Runtime authority before ready, preserve independently current public fingerprints/lifecycle, and reject stale credentials on first request. Current recovery only retires Owner authority. |
| [Audit values](../../src/backend/domain/owner_audit.py) and [record](../../src/backend/infrastructure/database/models/owner_audit_record.py) | Existing append-only successful/failure accounting | Current actor constraint admits only Owner/operator/unverified. Extend exact verified Runtime/Machine attribution and context instead of reusing an Owner actor or another audit system. |
| [Database composition](../../src/backend/infrastructure/database/sqlalchemy/session.py) | Explicit same-Session repositories, no autobegin, worker affinity, nested rollback-only and uncertain-commit semantics | Wire credential repositories and shared final authority into the same transaction. No generic UoW or database inside hardware/network calls. |
| [API entry point](../../src/backend/services/api/__main__.py), [Owner API](../../src/backend/services/api/owner_api.py), [Registry routes](../../src/backend/services/api/registry_routes.py) | One process, TLS, disabled forwarding/access logs, exact Owner operations | Entry point currently creates one listener with no proxy client authentication. Add a separate authenticated Runtime listener/application and coordinated lifecycle; preserve native 8000 behavior. |
| [Caddyfile](../../docker/caddy/Caddyfile), [Compose](../../compose.yaml), [preflight](../../docker/caddy/check_deployment.py) | Pinned standard Caddy, client CA AND full-leaf admission, raw-target exact health routes, stripped headers, storage/network separation | Currently forwards no Machine identity and authenticates only the backend server. Add exact Runtime paths and dedicated proxy client authentication; do not broaden `/api/*`. |
| [Frontend contract](../../src/frontend/__ai__.md), existing Registry/native broker | Typed target confirmation, Rust-held Owner credentials, no browser fallback, protected Workspace lifetime | Add native-only one-time enrollment credential presentation, public credential/session history and exact fresh administrative actions. No Runtime secret in React. |

### Conflicts and compatibility boundaries

These changes complete delegated Pass 3 requirements; they do not amend v2.3.
Pass 2's pending-only Runtime reactivation becomes conditional on retained eligible
credentials. Its ordinary association reassignment cannot remain a shortcut around
enrolled migration. Existing audit actors and health-only route checks require
explicit narrow extension. The roadmap's request to select an Agent adapter before
finalizing envelopes is satisfied here by a provider-independent signing/transport
contract and test harness; selecting a production Codex/Dot adapter remains Pass 4,
as the newer Owner handoff expressly requires.

The source-freshness finding is concrete: Registry `_write()` calls
`fence.require_final()` before `repository.serialize()`. A wait can cross a grant
or Owner Session deadline. Retain existing lock ordering but repeat validation
after obtaining Registry serialization. No fix was implemented in this design task.

## Actual standalone capability probes

Probes were outside the repository in a fresh private `lh-pass3-design-*` workspace.
They are disposable investigation fixtures, not production code or an implemented
Lighthouse protocol. No real protected credential, Owner authenticator, live PKI,
application database or current service was used. No host trust store, UAC or
Windows Hello interaction was required. No test host port was published.

### Dependency and Windows CNG probe

Actual Windows interpreter: **Python 3.15.1**, OpenSSL **3.5.9**. Existing packages:
cryptography **50.0.2**, Uvicorn **0.55.0**, Pydantic **2.14.4**. Public package
metadata identifies `http-message-signatures==3.0.0` as Python >=3.10, depending on
cryptography >=36.0.2 and http-sf >=1.4.0. Selected `http-sf==1.5.0` alongside the
existing cryptography pin. These two packages were installed with `--no-deps
--target` into the private probe directory; the application venv/locks were not
modified. The library's actual installed source/signatures were inspected.

Commands (probe root is the fresh private fixture directory):

```powershell
.\.venv\Scripts\python.exe -m pip install --disable-pip-version-check --no-deps --target <probe-root>/deps http-message-signatures==3.0.0 http-sf==1.5.0
.\.venv\Scripts\python.exe <probe-root>/signature-probe.py
```

That script called `pwsh -NoProfile -File <probe-root>/cng-probe.ps1` with a
library-prepared signature base. The script created one unique user-scoped persisted
Microsoft Software Key Storage Provider ECDSA_P256 key, export policy zero. Actual
private export failed. It signed the prepared SHA-256 digest through ECDsaCng;
the library verified the 64-byte RFC signature. Seven changes were rejected:
method, authority, target, Runtime, execution secret, signature and body bytes.
The exact temporary key was deleted and CngKey.Exists confirmed absence.
Only a public proof/capability report was retained; no private key was exported.
This proves protected **software** signing, not TPM attestation or application
enrollment, replay protection, Session isolation or Windows Machine mTLS.

### Linux verification and pinned Caddy/Uvicorn probe

Actual Linux interpreter: **Python 3.15.1**, Uvicorn **0.55.0**, OpenSSL **3.0.22**.
Used the existing verifier image
`sha256:a8f473fd10e031056c8c543de8089df2dea5605ac0a06e355ef9c294c77ece48` and
standard Caddy image
`caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0`.
The actual Windows CNG public proof also passed the library verifier in Linux;
combined existing/new package metadata passed `python -m pip check`.

The Linux checks used `docker run --rm --network none --read-only --cap-drop=ALL`,
read-only probe mounts, `PYTHONPATH=/probe/deps`, and these commands:

```text
python /probe/verify-cng-linux.py
python -m pip check
```

For transport, the probe orchestrator validated a disposable Caddyfile, created one
new internal Docker network and two specifically named fixture containers, without
host publications. Caddy received only its synthetic server key/chain, synthetic
proxy client key/leaf, public CAs and allowed public Machine leaf. No CA private
key was mounted. A synthetic backend ran two standard Uvicorn Server instances
on non-main threads. Runtime TLS trusted only the exact proxy leaf using
CERT_REQUIRED, partial-chain and strict verification; the issuer was not trusted.
Commands from the Codex checkout:

```powershell
.\.venv\Scripts\python.exe <probe-root>/prepare-tls.py
.\.venv\Scripts\python.exe <probe-root>/run-tls.py
```

Actual observations:

- A valid Machine reached Caddy, which authenticated to the Runtime listener.
  The RFC signature, body digest and signed certificate fingerprint verified
  after proxying with external authority reconstructed from fixed configuration.
- Injected caller fingerprint and forwarding/Owner/Origin fields did not become
  trusted identity. Caddy overwrote the fingerprint with its verified TLS value;
  the original legitimate signed fingerprint still matched.
- Missing Machine certificate and an unlisted Machine leaf from the correct CA
  were rejected before HTTP.
- Missing proxy certificate, a different proxy certificate from the **same issuer**,
  and a Machine certificate used as a proxy certificate failed the internal TLS
  handshake. This establishes leaf pinning rather than merely CA membership.
- A direct native-listener request with a forged Machine header returned 404.
- Five exact-route negatives returned 404: Owner API, query, duplicate slash,
  encoded alias and HEAD. Only the legitimate synthetic Runtime request reached
  the verifying application.
- Both fixture Uvicorn listeners stopped. All specifically named containers and
  the temporary network were removed, then absence was independently queried.

The capability fixture does not prove production route completeness, all TLS
expiry/CA/reload negatives, PostgreSQL authorization, audit, startup-crash handling,
HTTP/2 edge cases, established-connection revocation, a Windows certificate-store
client or the assembled Lighthouse application. Those are implementation acceptance
obligations, not completed tests. No standard library was replaced or upgraded
globally, and no production Caddy reload occurred.

### Private artifact identities

The private evidence workspace retains commands, probe source, public certificates
and summarized results. The source identities below make later reproduction/review
specific; their scripts are not application implementation committed by this task.

| Artifact | SHA256 |
| --- | --- |
| `signature-probe.py` | `0bc36e00e2644fa04014fe77676345f20b2d5e5a719d42f16dac4a3352f73177` |
| `cng-probe.ps1` | `4441745132fb3cce505e6dd7c55c33437187c693da3218a040553d30657f1a7f` |
| `tls-probe.py` | `b0e183069955d9f3794a8e64bea15359369b9ae3286f33716523d84e903c10b3` |
| `run-tls.py` | `8c116ff57f7e8e1c3c15e017bb8c7577cf43c2cd82942fde1b2c0e0cee0b264a` |
| `verify-cng-linux.py` | `1bbbdf55b5e9138720247bb8bd5b3390cc45a85124a74d6373503e45a8518e67` |
| Disposable `Caddyfile` | `0c1f4afc41c28c862a3ae33ded670f4fe25d7b215ceb500ade48c84f3e1662ca` |

## Evidence inherited, not rerun or expanded

Codex's independent final Pass 2 review at d5e59bed used actual Linux/Python 3.15.1
and PostgreSQL 17.12: 304 discovered, **295 passed and nine external OpenBao checks
skipped**, zero failures/errors. At the earlier unchanged frontend/native tree,
165 frontend tests, type/build and 29 native tests passed. This investigation
verified identical merged source; it did not rerun those suites or promote nine
skips into passes. See [Pass 2](agent-registry-pass2.md) and the
[approval](https://github.com/craigholland/lighthouse/pull/72#pullrequestreview-6145664676).

Pass 1's [preflight record](agent-registry-pass1-preflight.md) includes a real
disposable Windows Hello registration/assertion and separate ACL checks. It does
not establish the full installed desktop/credential-hygiene walkthrough, actual
lock/suspend/reboot transitions, every process-kill interruption, end-to-end elevated
operator ceremony, or combined PostgreSQL/OpenBao restore. Its nine real-vault
checks were also skipped when not configured. Pass 2's scope approval and these
new capability probes do not retroactively supply full independent Pass 1 security
approval or production acceptance. Carry those limits into Pass 3's final evidence.

No production enrollment, Runtime trust, Agent availability or Pass 3 completion
is claimed. Initial documentation commit
`23523eba050cae0817b3d62dc164eff2abe928be` resolved 103 relative Markdown targets
in its five changed/new files; staged Git whitespace checks passed. Application source,
migrations, Docker/dependency configuration and the archive are unchanged.

## Owner-approved policy and requested refinements — 2026-12-02

Craig explicitly approved conservative exceptional Owner recovery even without a
database restore: an advance of the protected Owner epoch retires all previously
issued Runtime keys and Machine certificates, invalidates Sessions and outstanding
enrollment and requires explicit reactivation, new Machine certificates and fresh
enrollment. Routine login/logout/fresh verification do not trigger that policy.
The [design brief](agent-registry-pass3-design.md#explicitly-approved-owner-decision--exceptional-recovery)
records it as approved. This approval does not release the implementation gate.

The design now also specifies the pre-signing Session UUID/expected and proposed
fence tuple, final serialized stale-proposal rejection, a KEVEN-local Caddy loopback
path without wider firewall rules, and a
[provider-independent client contract](agent-registry-runtime-client-contract.md)
for Pass 4. The candidate destination remains in the durable migration transition;
preparation does not open another RuntimeMachineAssociation.

This refinement is documentation only. A metadata inspection of the existing
Windows System.Net.Http 10.0 API confirmed the presence of SocketsHttpHandler's
ConnectCallback and SslOptions properties. That is not a Schannel connection test.
No new CNG key, certificate-store entry, service, network binding, firewall rule,
application code or migration was created or changed. No production or disposable
Runtime enrollment, new PostgreSQL race or combined KEVEN ingress acceptance ran
in this documentation increment. The previous standalone capability results retain
their original scope; the new acceptance requirements remain to be demonstrated
after Craig releases implementation. Final documentation/GitHub checks belong to
the exact refinement commit recorded in Issue #73.

## Owner implementation release — 2026-12-02

Craig explicitly directed Codex to activate Issue #73 so Dot can begin. This
releases implementation and disposable testing of the technical design/refinements
at `1f01a8e7f6da358429e50027f04dea4338747979`, including the approved recovery
policy and client contract. The subsequent documentation status update records
that authorization without changing technical scope or executing implementation.
Issue #73 records the release and exact documentation import sequence. Production
provisioning, actual Agent enrollment, live deployment/operational changes and
Pass 4 remain unauthorized. Codex independently reviews; Craig retains merge authority.
