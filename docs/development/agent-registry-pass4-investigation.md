# Pass 4 repository investigation

Date: 2026-12-02. Investigator: Codex, Lead Engineer / Technical Architect.
Status: **design preparation only; implementation is not authorized**.
Read with the [proposed design](agent-registry-pass4-design.md) and
[gated Dot handoff](agent-registry-pass4-handoff.md). The Owner's Pass 4 assignment
and [Specification v2.3](../architecture/agent-registry-identity.md) govern scope.

## 1. Verified baseline

Fetched `development` is `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`, the merge of
[PR #74](https://github.com/craigholland/lighthouse/pull/74). GitHub independently
reports the PR merged. There are no subsequent development commits at this check.
Its tree matches reviewed head `60deb39c14f7ef734ffdc0b7330f9c10bbf3c872` exactly.
The reused Codex checkout was clean before creating
`codex/agent-registry-pass4-design`; Dot's checkout was not changed.

```powershell
git status --short
git fetch origin '+refs/heads/development:refs/remotes/origin/development'
git rev-parse origin/development
git log --oneline e5688cd..origin/development
git diff --quiet 60deb39 e5688cd
.\.venv\Scripts\python.exe -m alembic heads
```

Alembic reports **one head, `20261202_09`**, whose parent is `20261202_08`.
This was migration-file inspection, not a production database query or migration.
Recheck both Git and Alembic before implementation; do not reserve a revision by
rewriting an existing migration.

Read the active README, AGENTS, Craig Architecture/core/Python/planning guidance,
bindings and backend/frontend/development/Docker local contracts. Traced the
Pass 3 services, repositories, signature/certificate adapters, ingress, native
Owner actions, recovery/operator wiring, Registry UI and disposable tests.
No archived implementation or the separate Party/history research was used.

## 2. Reuse and concrete extension points

Paths in this table are relative to the repository root.

| Existing owner | Observed behavior | Pass 4 consequence |
| --- | --- | --- |
| `domain/runtime_session.py`, `runtime_operation.py` | Exact binding, epoch/counter fence, original proposal and Session receipt; no presence model. | Preserve identity/receipt types; introduce explicit current-lease and observation values. |
| `services/runtime_sessions.py`, `runtime_session_policy.py` | Serialized creation/replacement, final authority/time checks, one-use proof and immutable result recovery. | Reuse for initial/replacement Sessions; renewal is a separate use case. All live-slot decisions must consume the current lease. |
| `infrastructure/adapters/runtime_signatures.py` | Maintained RFC 9421 implementation, raw-body digest, fixed origin, P-256, strict components/header/framing rules. | Extend finite purpose/route lists; do not invent a provider-specific signature protocol. |
| `services/api/runtime_session_api.py`, `runtime_app.py` | Bounded Runtime POSTs, sanitized errors and distinct route surface. | Add narrowly named heartbeat/recovery dispatch and current Session inspection. No Owner route on Runtime ingress. |
| `runtime_startup.py`, `runtime_listener.py` | One process, paired TLS listeners, shared admission/disposal and bounded maintenance. | Preserve lifecycle; extend bounded housekeeping, never presence creation on startup. |
| `docker/caddy/Caddyfile.runtime`, `compose.runtime.yaml` | Opt-in Runtime candidate; verified Machine leaf and pinned proxy leaf; finite raw targets; base deployment remains health-only. | Explicitly add new heartbeat targets to the candidate. No automatic production cutover or extra published backend port. |
| `services/contracts/runtime_session_store.py`, SQL Session store | One transaction graph, locked exact authority, fresh PG time, active-slot uniqueness. | Extend a focused current-lease projection; retain Registry serialization initially. |
| `migrations/versions/20261202_09_runtime_authority.py` | Immutable 60-second initial lease, terminal/history triggers and 24-hour operation-verifier redaction. | A mutable renewal cannot simply update the existing Session row or reuse its expiring operation verifier. |
| `services/registry_service.py`, Registry repository | Cascaded Session invalidation, fence changes, key/certificate revocation and transition activation. | Every presence/inspection path must observe those same changes. No independent lifecycle authority. |
| `runtime_trust_recovery.py`, `runtime_trust_store.py`, private Rust operator | Protected current inventory, recovery epoch, cumulative denies, retirement and exact digest receipts. | Extend the versioned public capture for manifest high-water/gaps; invalidate observations/evidence applicability on exceptional recovery. |
| `owner_write_fence.py`, `owner_api.py`, Owner audit stores | Current Owner Session, exact-body fresh grant, atomic success audit and uncertain-result handling. | Use for integration binding, manifest publication, verification attestation and draining intent. |
| `src/frontend/src/api/runtimeTrust.ts`, `views/*TrustPane.tsx`, native broker | Typed native administration and bounded public authentication histories. | Add distinct presence/context/capability views; keep secrets outside React. |
| `tests/runtime_wire/`, `runtime_recovery_fixture.py`, actual PG tests | Windows CNG/Schannel, Linux wire conformance, post-commit loss and populated restore/restart coverage. | Extend these fixtures; synthetic provider events supplement, rather than establish, actual Codex integration. |

## 3. Required changes and conflicts

1. **Original receipt versus renewable authority.** The Session SQL check requires
   `lease_expires_at = created_at + 60 seconds`; the history trigger rejects ordinary
   Session updates except closure. Original operation recovery promises the original
   deadline. The proposal adds Session-owned renewable state beside that receipt.
2. **Long execution versus 24-hour receipt retention.** The SQL Session reader obtains
   the execution verifier from the creation operation, which maintenance clears after
   24 hours. That cannot authenticate indefinitely renewed work. Keep the operation
   cutoff and store a separate Session-lifetime hash of the same execution secret.
   This is no new credential or competing authentication principal.
3. **Replacement observation versus renewal.** Replacement preparation currently
   compares the observed old lease for equality. With heartbeats it must retain that
   signed observation while validating the current lease independently. Session UID
   and fence remain the replacement comparison boundary; renewal must not silently
   cancel or rebase an approved replacement.
4. **Append-only proofs versus routine traffic.** Reusing the historical challenge
   table for every heartbeat would retain thousands of rows daily per Runtime.
   Use bounded one-use presence challenges and shared durable issuance budgets,
   retaining the same cryptographic profile and admission limits.
5. **Current metadata queries.** `runtime_metadata_store.leases()` directly evaluates
   the original lease. Its projection and every other eligibility consumer must use
   one shared current-lease rule; a green UI alone cannot make a Session valid.
6. **Operational semantics before WorkAssignment.** The specification describes Busy
   in terms of work that this pass must not persist. Recommend an explicitly approved
   Pass 4 interpretation using observed provider execution, without creating an
   assignment or claiming useful progress. Paused and Draining need equally honest
   provenance and support limits; see design decisions D3 and D5.
7. **Current contracts describe earlier deployment limits.** The base health-only
   Caddy contract, native Owner path and no-sidecar frontend rule must not be silently
   broadened. The new Connector is a separately operated, explicitly approved outer
   integration; activation remains a separate operational proposal.

These are planned extensions, not defects attributed to the bounded Pass 3 task.
No executable fix is included in this design branch.

## 4. Installed Codex and public interface evidence

Actual Windows CLI: **`codex-cli 0.171.0-alpha.13.2`**. Actual platform used for
the non-Agent probes: Python **3.15.1**, PowerShell **7.6.9**, .NET **10.0.14**.
No SDK version was inferred from an archived implementation.

```powershell
codex --version
codex --help
codex app-server --help
codex app-server daemon --help
codex app-server proxy --help
codex app-server generate-json-schema --out <private-evidence-directory>
codex app-server generate-json-schema --experimental --out <private-evidence-directory>
```

The generated non-experimental aggregate schema SHA256 is
`6207620bfd8e98a03a36330ed5e416b551086b91202f93a3759a937065bf2ca7`.
Observed schema facts: `thread/read` supports metadata-only reads;
`thread/loaded/list` lists loaded IDs; thread status is `notLoaded`, `idle`,
`systemError`, or `active`, with `waitingOnApproval`/`waitingOnUserInput` flags.
The `paused` value found in this schema belongs to **ThreadGoalStatus**, not
ThreadStatus. It cannot establish a paused execution context.

The [current official App Server documentation](https://learn.chatgpt.com/docs/app-server)
describes JSON-RPC, stdio, local Unix-socket WebSocket framing, metadata-only reads
and thread status. It still labels TCP WebSocket experimental/unsupported.
Stored thread metadata is not evidence that a thread is loaded. Installed CLI help
also advertises a separate CLI TUI client through `--remote unix://PATH`.
No TUI work, thread load, resume or model invocation was tested here.

### Disposable probes and corrected assumptions

All processes used an empty disposable `CODEX_HOME`, scrubbed provider-credential
environment, disabled optional apps/plugins in the final local-socket probe and
test client identity. The inference provider was directed to an unused loopback
endpoint; no model request was sent. No live Codex socket/home or credentials were
read. No Agent thread was created or resumed.

| Probe | Actual result | Limit |
| --- | --- | --- |
| Direct stdio initialize / empty loaded list / absent-thread read | Passed; zero loaded threads and an error for a random nonexistent ID. | No execution-context availability or inference demonstrated. |
| Bare JSONL through the byte proxy / guessed socket paths | Did not establish RPC. | Neither an unsupported-Windows claim nor a supported JSONL proxy was justified. |
| Native .NET ClientWebSocket over the actual disposable local Unix control socket | Two independent sequential clients initialized, read an empty loaded list and rejected an absent thread. Server stayed running when each observer disconnected. No TCP listener was used. | Correct local framing demonstrated; coexistence with a working Owner TUI and real context remains acceptance work. |
| Native WebSocket close | The peer closed without completing the close handshake, after successful RPCs. | Preserve this evidence. Bound close, dispose/abort only the observer connection; do not kill the Agent host or reinterpret close as Agent completion. |
| Current-user DPAPI | Random-secret round trip passed; plaintext absent from ciphertext; tampering rejected; no UI. | Does not isolate secrets from trusted same-user agents, administrators or full host rollback. |

Python on this Windows installation does not expose `socket.AF_UNIX`. The proposed
Windows helper therefore uses existing .NET platform APIs; it does not require a
Python WebSocket package or an experimental TCP fallback. Microsoft documents
[current-user DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)
and [.NET custom TLS chain policy](https://learn.microsoft.com/en-us/dotnet/api/system.net.security.sslclientauthenticationoptions.certificatechainpolicy?view=net-10.0).
The earlier actual CNG/Schannel Caddy proof remains separate evidence.

One diagnostic cleanup initially encountered read-only temporary Git pack files.
No matching disposable processes remained; cleanup was corrected to handle those
attributes within the verified temporary directory and absence was verified.
Final probes removed their processes, socket and isolated homes. No firewall,
trust store, service registration, Owner console or deployment was changed.

Private reproducibility artifacts, outside Git: schema bundles, `probe.py` helpers,
the final `probe-custody.py` / `probe-unix.py` drivers, `unix-client.ps1` and result
JSON. The custody driver SHA256 is
`e86e2cb1966dd04e722daca021fcbe9e1b83781c5470fead04b4e08fb3f26027`.
The final Unix driver SHA256 is
`437a947155bb51b4899e70f5e9a379419ea675fcd23d8435fd1e0985068f5395`;
its native client SHA256 is
`df43442ce697ca9e4c6a81bd260025ed33159061c87b4123b0e5a2c205c2c278`.
These identify disposable investigation source, not production Connector code.

## 5. Recommendation and acceptance dependencies

Craig explicitly accepted a **separate App Server context** for the first integration
in this discussion. This does not select an actual thread, authorize authentication,
enrollment or execution, or claim inheritance of this desktop chat's history.

Recommend an independently Owner-operated App Server and Owner-operated Codex TUI,
plus a separate observer/heartbeat Connector. Use the documented local control
socket with explicit private binding and native WebSocket framing. StdIO remains
a demonstrated alternative for a host that owns the single stream, but would need
an integration with that host; a raw byte proxy is insufficient. Do not attach to
the existing desktop's private internals or turn the Connector into an Agent host.
The local attachment and Windows helper proposal still require Craig's D1 approval.

Actual acceptance must prove the configured exact context, loaded/idle/busy/waiting,
provider unavailability, observer disconnection and independent heartbeat behavior.
Read-only metadata success does not prove model access or meaningful Agent work.
Controlled Agent activity and provider login require a later concrete approval.
There is no technical basis here to claim a Dot adapter or universal host support.

The merged source inherits the [PR #74 approval](https://github.com/craigholland/lighthouse/pull/74#pullrequestreview-6156606580):
339 backend tests passed with nine external OpenBao skips, 35 native tests and the
actual Windows/Linux Caddy workflow. These suites were **not rerun for this
documentation-only investigation**. The earlier 173 frontend tests/build and nine
Caddy structural checks remain earlier evidence. Pass 1 installed-app/host-lifecycle,
interactive operator, real-vault and combined PG/OpenBao acceptance gaps remain.

The [handoff acceptance matrix](agent-registry-pass4-handoff.md#4-acceptance-matrix)
separates disposable implementation verification from actual Agent and production
gates. Stop after this proposal and its design-gated Issue; Dot must not implement
until Craig approves the decisions and explicitly releases that Issue.

## 6. Design-delivery verification

The five changed/new files are documentation only: investigation, design, handoff,
roadmap and development local contract. Checked 99 local Markdown targets/anchors,
balanced code fences and Git whitespace; archive tree matches the reviewed merge.
No application source, migration, dependency or deployment file changed. The probe
results above are current investigation evidence; implementation regression and
actual Agent acceptance remain the handoff's future obligations. Delivery commit
and the gated Issue/PR are recorded together on GitHub rather than embedding a
self-referential commit hash in these files.
