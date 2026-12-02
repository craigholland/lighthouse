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
   Use bounded one-use presence challenges. The follow-up recommends dedicated
   presence admission instead of the original shared budgets, retaining the same
   cryptographic profile and all legacy limits; see §7 and design D2.
5. **Current metadata queries.** `runtime_metadata_store.leases()` directly evaluates
   the original lease. Its projection and every other eligibility consumer must use
   one shared current-lease rule; a green UI alone cannot make a Session valid.
6. **Operational semantics before WorkAssignment.** The specification describes Busy
   in terms of work that this pass must not persist. Recommend an explicitly approved
   Pass 4 interpretation using observed provider execution, without creating an
   assignment or claiming useful progress. The follow-up proposes a formal
   OperationalState/ParticipationMode split and explicit v2.3 clarification; Paused
   requires supported evidence. See design decisions D3 and D5.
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

The original five-file package at `9542ec1b284dce871d720267d357312cb61ee286`
was documentation only: investigation, design, handoff, roadmap and development
local contract. It checked 99 local Markdown targets/anchors, balanced code fences
and Git whitespace; archive tree matched the reviewed merge.
No application source, migration, dependency or deployment file changed. The probe
results above are current investigation evidence; implementation regression and
actual Agent acceptance remain the handoff's future obligations. Delivery commit
and the gated Issue/PR are recorded together on GitHub rather than embedding a
self-referential commit hash in these files.

## 7. Follow-up design review — evidence and calculations

The Owner requested review of capacity, participation intent, verification
freshness, platform portability and capability/attestation semantics. This is
**another design-only revision**, not approval of D1–D5 or release of G1/G2/G3.
The design/handoff retain those gates. The already accepted separate App Server
context is not reopened. No Agent process, model request or provider login ran
for this follow-up; earlier empty-host observations above remain attributed to
their original probes.

### Actual source observations, not proposed behavior

Re-fetched development: still `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`.
Alembic still one head `20261202_09`. Working design parent is `9542ec1`.
Read the current eight requested documents, the relevant v2.3 identity/trust/
capability/presence/role boundaries, Pass 3 security/client/recovery contracts and
the following concrete code. These findings revalidate source rather than infer
implementation from the previous Pass 4 proposal:

| Source | Revalidated finding |
| --- | --- |
| `services/runtime_sessions.py:issue_challenge` | Reads current protected admission and serializes Registry; final fresh PG time, shared `(30,120,4,256)` count limits; Session inspection challenges shortened by lease. |
| `services/runtime_enrollment.py:challenge` | Candidate/enrollment/transition recovery uses the same challenge store/count limits, exact candidate and observed Machine leaf, with own expiry checks. |
| `infrastructure/database/repositories/runtime_sessions.py:challenge_counts` | Recent issuance counts all purposes/consumed challenges in one exact rolling minute; outstanding count is Runtime **and** certificate plus installation-wide, not one four-slot budget for the whole Machine. |
| `services/api/runtime_session_api.py:_ProofRate, dispatch` | One process-local locked monotonic deque at 60/cert, 240/global; charges signed submissions, enrollment upload and certificate probe. Ordinary challenge issuance bypasses it. A second deque samples denial audit at 2/cert, 24/global. Attempt counters reset on restart. |
| `infrastructure/adapters/runtime_signatures.py` and Session final proof handling | Maintained RFC verifier, exact signed body/target/coverage/algorithm/key/nonce/times, execution-secret hash and TLS-derived leaf. Final transaction checks current tuple/fence/nonce/time and consumes once. Rate admission is not authentication. |
| `migrations/versions/20261202_09_runtime_authority.py` and authority records | Retained historical challenge identities with certificate/issued-time and nonce-retention indexes; cleanup redacts, not deletes history. Existing Session immutable receipt/24-hour verifier issue remains as previously reported. |
| Runtime domain/service models, current Registry UI | No implemented operational enum/ParticipationMode/capability manifests. Proposed new status APIs need an explicit v2.3 amendment, not a compatibility shim for an existing wire consumer. Existing lifecycle/authentication behavior remains. |

Existing rolling counts are correct for low-volume control operations but would
continually scan/count pulse history if reused for every heartbeat. The shared
signature deque would also block growth even if only issuance were separated.
Registry serialization/current authority checks can be reused, but throughput
under one shared Registry lock has **not** been measured for the new workload.

### Calculations

Pure Python 3.15 arithmetic was run using private `review-calculations.py` with
`review-calculations.json` results and SHA256 identities of the six inspected
source/migration files, beside the original private design evidence. It uses no
database, socket, key or provider. Exact parent `9542ec1` and production baseline
`e5688cd` are recorded in that output. Command:

```powershell
.\.venv\Scripts\python.exe <private-evidence-directory>\review-calculations.py
```

| Runtimes | Normal pulse issues and valid signatures/minute, each | Legacy issue headroom global / one shared certificate | Proposed dedicated 600 issue headroom, either scope | Proposed issues with 50% extra recovery |
| --- | ---: | ---: | ---: | ---: |
| 1 | 4 | 116 / 26 | 596 | 6 |
| 5 | 20 | 100 / 10 | 580 | 30 |
| 10 | 40 | 80 / -10 | 560 | 60 |
| 25 | 100 | 20 / -70 | 500 | 150 |
| 50 | 200 | -80 / -170 | 400 | 300 |
| 100 | 400 | -280 / -370 | 200 | 600 |

Legacy signature-only theoretical ceilings are 15/certificate and 60/global,
while shared issuance limits reach 7/certificate and 30/global with no other
demand. Consumed challenge issuance is still charged. For N Runtimes, additional
recovery fraction p and other issue demand L, `4*N*(1+p)+L` must fit each shared
budget. Other operations and rejected proofs lower available headroom. Multiple
Runtimes sharing a Machine certificate are therefore a real bottleneck.

The proposed separate profile at 100 Runtimes admits 400 normal issues/proofs,
200 extra recovery issues and up to 1,200 signed attempts per minute at both scopes;
all legacy operations keep 30/120 issuance, 60/240 attempt and 256 global open limits.
Presence has its own 400 global open slots, with the four-open Runtime/certificate
bound still combined. Total possible open proofs 656. All-one-certificate case is
explicitly included; no unstated seven-Runtime Machine restriction survives.

At 100, normal pulse processing implies about 20 SQL transactions/second (issuance,
pre-signature public-material read and final acceptance are separate scopes) and
2,000 row mutations/minute before pruning/state changes. At one Runtime there
are 5,760 pulses/day and about 28,800 mutations, but no permanently appended pulse
rows/audit. These are design row-operation estimates, **not measured WAL, latency,
CPU or throughput**. Two hundred Runtimes exceed this profile; even a larger
1,200/minute headroom profile would need real load evidence. One hundred Session
creations sharing a certificate still need at least four legacy batches, roughly
three minutes from first to last batch before other demand. Dedicated presence
preserves that control capacity rather than accelerating initial enrollment.

### External documentation versus local evidence

Official [Add-Type documentation](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/add-type)
supports source-defined in-memory .NET classes/PInvoke. The earlier native probe
ran with installed PowerShell 7.6.9/.NET 10.0.14. This supports a no-SDK runtime
candidate, **not** an already verified production helper package or Windows
PowerShell 5.1 compatibility. Exact helper source/runtime/IPC pinning and actual
native tests remain required; the platform-neutral contract must not expose it.

Official [Secret Service documentation](https://specifications.freedesktop.org/secret-service/latest-single/)
describes secret storage and lock/unlock; it does not expose native signing or
guarantee a selected implementation's custody policy. Official
[systemd credential documentation](https://systemd.io/CREDENTIALS/)
provides a headless encrypted-credential candidate with TPM/host-key and memory
delivery options. Neither was installed, unlocked or tested here. They identify
concrete future Linux mechanisms, not acceptance or a requirement to add systemd
to Lighthouse. Encrypted software keys remain exportable to the authorized process;
a plain 0600 PEM is not automatically equivalent to Windows non-exportable CNG.

### Engineering recommendations and assumptions

- **D1:** neutral core with orthogonal provider/platform adapters; implement/test
  Windows first, preserve backend Linux and fixture evidence, separately gate
  production Linux/macOS custody. Keep the accepted independent Owner host/context.
- **D2:** separate fresh-challenge presence class is the smallest compatible
  extension. Session-bound nonce chains could reduce writes, but add recovery and
  protocol complexity. Propose 100 concurrent/all-shared target +50% issue headroom,
  fixed bounded cache/windows, unchanged legacy controls, actual load/saturation
  acceptance. Target, limits and latency criterion remain Craig decisions.
- **D3:** move Draining to Owner-only ParticipationMode; make Busy explicitly
  observed execution and future WorkAssignment independent. Requires approval of
  a v2.3 amendment; none has been silently made. Preserve mode/role reservations
  through lifecycle/recovery and disclose external Agent-control limits.
- **D4:** explicit integration/Agent claim kinds; bounded adapter facts/proposals,
  Owner publication and acceptance with separate producer/verifier/attesting
  authority. Reuse one atomic immutable result/acceptance record, not an evidence
  engine. Integration success is not a business-capability demonstration.
- **D5:** no universal 24-hour verification expiry; named method-specific,
  change-driven scope validity, latest-failure suppression, unknown required factors
  inconclusive. Observation freshness and retention remain separate proposed rules.
  This leaves unobserved provider changes as a stated limit, not a guaranteed
  timeless capability or excuse for a ceremonial daily re-attestation.

The [design](agent-registry-pass4-design.md) records evidence, alternatives,
tradeoffs, exact invalidation/state matrices and remaining Owner choices for every
decision. D4/D5 are coupled; D1 supplies provenance and D2 capacity must be verified
on its real implementation. Recovery capture v2 additionally preserves participation
mode/latest result summaries. PostgreSQL stays the only authoritative server store;
no Redis, verification service, generic architecture research or Pass 5 work.

This revision changes the same five documentation files only. Local target/anchor,
fence, arithmetic, scope and whitespace checks are rerun and the exact final
commit/results recorded on Issue #75 and draft PR #76. The approved specification,
client contract, production source, migrations, locks/dependencies and deployment
remain unchanged. Full application/native/load tests were not run: no new executable
behavior exists to test and G1 remains closed.

The follow-up checks found 100 local targets/anchors, one valid JSON example and
six capacity cases; scope/archive and Git whitespace passed. An initial private
checker invocation incorrectly forced `core.autocrlf=false`, treating existing
CRLF lines as whitespace; it was corrected to honor repository normalization and
the same checks passed. No application test failure or source fix is implied.
