# Pass 4 repository investigation

**Subsequent Owner amendment, 2026-12-03:** this investigation retains its dated
600-profile analysis and original release state. G1 was subsequently released,
Codex took implementation ownership, and Craig approved the
[750/minute global/per-certificate issuance amendment](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7391365791).
The current design/client/specification govern that profile. G2/G3 remain closed;
historical sizing calculations and trial results are not current acceptance.

**Owner-selected provider refresh, 2026-12-03:** Craig chose the installed
`codex-cli 0.173.0-alpha.4.1` as the next G2 target, with offline pin preparation
only. Its binary SHA256 is
`47240fce05f01962ab3b12ee04b2cccdb225e8f9b7be1da8143da0ff7422f30e`;
generated non-experimental aggregate schema SHA256 is
`b10b8bc4435e24ea060b2b3f5e6126f651f6412f5c94929d3eea742b5b9d1387`.
Schema generation used a disposable empty Codex home and scrubbed credential
environment. No App Server/context, TUI or model was started. `InitializeParams`,
`InitializeResponse`, `ClientInfo` and v2 `ThreadReadParams`, `ThreadReadResponse`,
`ThreadStatus` exactly match the original snapshot. This is a scoped static
comparison, not proof of actual TUI coexistence or all transitive schema types.
The Windows observer and packaged-source pin use this selected build; five actual
native journal/observer tests passed, including malformed/foreign/version/EOF,
no-approval-response, crash-before-promotion and owned-helper stall cases. The
original inventory below is retained as dated evidence. G2/G3 remain closed.

Date: 2026-12-02. Investigator: Codex, Lead Engineer / Technical Architect.
Status: **design preparation only; implementation is not authorized**.
Current decision status: **all nine decisions approved; final design and Dot
handoff prepared; only Craig's final review and explicit Issue release remain.
Implementation/G1/G2/G3 stay closed.** Sections 1–8 retain dated evidence/proposal
history; §9 records final approved architecture and supersedes all earlier
pending-decision wording. Historical recommendations are not current blockers.
Section 10 records the final bounded documentation refinements; all nine decisions
remain approved and every implementation/actual-operation gate remains closed.
Read with the [consolidated design](agent-registry-pass4-design.md) and
[gated Dot handoff](agent-registry-pass4-handoff.md). The Owner's Pass 4 assignment
and [Specification v2.5](../architecture/agent-registry-identity.md) govern scope;
the specification links unchanged historical v2.3 at its immutable commit.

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
The original local attachment/helper proposal required D1 approval; Craig has now
approved it, as recorded in §8. This is not permission to operate it live.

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

## 7. Historical follow-up design review — evidence and calculations

The Owner requested review of capacity, participation intent, verification
freshness, platform portability and capability/attestation semantics. This is
the design-only revision at `7b7f7f8201e63e655645f0600673df1cc815a464`, before
D1–D5 approval; it released no implementation gate. Those decisions are now
approved under §8. The already accepted separate App Server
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

### Historical engineering recommendations and assumptions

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

That revision changed the same five documentation files only. Local target/anchor,
fence, arithmetic, scope and whitespace checks are rerun and the exact final
commit/results recorded on Issue #75 and draft PR #76. The approved specification,
client contract, production source, migrations, locks/dependencies and deployment
remain unchanged. Full application/native/load tests were not run: no new executable
behavior exists to test and G1 remains closed.

Those follow-up checks found 100 local targets/anchors, one valid JSON example and
six capacity cases; scope/archive and Git whitespace passed. An initial private
checker invocation incorrectly forced `core.autocrlf=false`, treating existing
CRLF lines as whitespace; it was corrected to honor repository normalization and
the same checks passed. No application test failure or source fix is implied.

## 8. Historical design consolidation at 1681d40 — A–C evidence

Craig's **Pass 4 Final Design Consolidation**, supplied 2026-12-02, explicitly
approves D1–D5 and the autonomous Machine-local Connector. Source document SHA-256:
`e617c6d634b35a47c395547c58598a20d68af869c70991638bad3c2238cd3381`.
This identifies the supplied instructions, not a new authentication/approval protocol.
Implementation, G1, G2 and G3 remain closed. A1/B1/C1 recommendations are separate
final-review choices, not decisions silently inferred from D approval.

Re-fetched development remains `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`; one
Alembic head `20261202_09`. Starting design head was `7b7f7f8`. No production source,
migration, dependency or deployment changed. The active specification advances to
v2.4 with the complete unchanged v2.3 linked at immutable baseline and its content
digest. This preserves historical approval while explicitly amending Busy/Draining
and other approved semantics. The runtime client contract now distinguishes old
Pass 3 guarantees, approved Connector responsibilities and pending A–C detail.

### A — actual issuance behavior, bounded-retention consequence and recommendation

Reinspected `RuntimeChallenge`, `RuntimeSessions.issue_challenge()`, enrollment
issuance, `SqlRuntimeSessionStore.add_challenge/challenge_counts/consume()` and
the current Runtime store contract. Every successful new issuance generates fresh
random nonce/UUID and stores only a hash; it cannot return a lost original nonce.
Existing operation recovery is not issuance replay. Counts charge newly inserted
challenges even when consumed later. No Pass 4 idempotent issuer exists to test.

Design A1 therefore specifies stable intent/fingerprint lookup before new-issuance
accounting, with proof/descriptor/window updates in one transaction. Exact replay
creates zero new proofs and zero issuance credits; duplicate concurrency/rollback/
restart semantics are explicit. The returned public nonce needs a bounded short-lived
cache, redacted at terminal state, not a server execution-secret store. Signatures,
secret, current authority and one-use consumption still authorize the mutation.

There is a genuine bounded-history tradeoff: an arbitrary forever UUIDv4 intent
set plus forever exact status requires permanent per-pulse metadata. The A1
recommendation uses Session-local counters and standard **transient UUIDv5** labels,
fixed descriptor slots and a signed-closure watermark, preserving entity/challenge/
old-operation UUIDv4 IDs. Python's maintained
[UUID documentation](https://docs.python.org/3.15/library/uuid.html#uuid.uuid5)
defines namespace/name UUIDv5; it is not used as authentication, cryptographic proof
or random nonce. Older terminal detail becomes explicit 410, not a freshly minted
challenge or invented original status. Current/retained exact statuses remain.
That identity/cache/retention choice requires **Craig's A1 approval**; no claim
that the original Pass 3 implementation already supports it.

Recovery issuance has its own stable child identity and exact-retry behavior.
Fresh child proofs are charged normally; unsigned issuance cannot close parent
uncertainty, advance heartbeat/lease/fence or evict a live proof. A lost original
issuance before commit is resolved by the same signed serialized recovery as one
lost after commit. Delayed original requests cannot commit after signed closure.
The journal preserves intent before issuance and descriptor before submission.
The design/handoff list real-PG/wire tests after G1 release; none ran here.

Calculations remain: 400 normal issues/minute at 100 Runtimes, 200 extra recovery,
400 presence open slots and combined four-open pair bound. Exact issuance retries
add HTTP/DB work but **zero new-issuance credits**, so admission arithmetic is not
a duplicate-request DoS/latency guarantee. The three-SQL-scope estimate remains
20 transactions/sec for normal pulses. No load measurement or quota increase.

### B — actual installed schema and official contract

Read the existing generated default-schema `v2/ThreadReadResponse.json` and
`v1/InitializeResponse.json`; no schema-generation process or App Server was started.
The first guessed root Initialize path was absent; inspection used the actual v1
file. Thread fields identify thread/tree membership, creation/modification and
current status. Initialize exposes platform/home/user-agent, not a documented
actual-context incarnation. `sessionId` is shared across the same session tree;
it is not a reload-generation witness. `ThreadGoalStatus.paused` remains unrelated
to execution pause. Rechecked the official
[App Server documentation](https://learn.chatgpt.com/docs/app-server), which
distinguishes tree IDs, loaded status and metadata reads; notifications are not
proof of continuous coverage through a polling/disconnection gap.

Recommend Available/Unavailable/Unknown context availability and a separate
OperationalState. A loaded accessible approval wait is Available + Awaiting input.
An observer-generation UUID changes on IPC reconnect; actual context generation
needs an independently evidenced incarnation and otherwise stays null/unknown.
Do not use thread/tree ID, timestamps, PID or reconnect as a fake incarnation.
Unknown generation does not prevent fresh Available/Busy observations, but D5
profiles requiring it stay Inconclusive. Structural/adapter conformance do not
automatically expire on observer reconnect. **B1 asks Craig to accept this honest
initial Codex evidence limit**, or explicitly require another reviewed witness.
No controlled Agent reload or actual context acceptance was performed.

### C — identity/admission stages and realistic fairness

Reinspected `_ProofRate.take()` and HTTP dispatch: per-certificate/global charging
occurs before signature verification. Challenge binding/verifier/authority reads
do not prove possession of the Runtime signing key. After successful signature,
original secret and final current-state checks, that exact Runtime can be trusted
for attribution. Its already-spent challenge/pre-crypto capacity is not recoverable
by adding a later fair-share check. Four open proofs bound concurrency, not rate.

One authenticated Runtime can exhaust the approved shared allowance and cause
sibling expiry. A claimed-UID pre-crypto quota can be used against another Runtime;
fake-ID allocation also risks unbounded state. Hybrid fair allocation requires a
new authenticated-issuance/reservation or scheduling policy, not just another
dictionary counter. No such framework is recommended for 1.0.

**C1 recommendation:** explicitly accept the Machine certificate/installation as
a shared admission availability/failure domain for 1.0. Preserve all fixed budgets,
bounded storage/queues, idempotent retries, client backoff/phasing and diagnostics;
make possible sibling expiry under noisy/malicious traffic an honest limit. No
per-Runtime quota, extra certificate provisioning or budget increase. Craig's risk
acceptance is required before release; D2 capacity approval did not imply fairness.

### Consolidated ownership, consistency and evidence limits

The autonomous Connector is a Machine-local service, not a new backend microservice.
It owns internal Session/heartbeat/observer/journal/health loops with no desktop
dependency and no Agent-host control. Windows first; Linux production Connector
explicitly deferred beyond Pass 4 and Lighthouse 1.0, preserving backend Linux/wire
tests. Capability producer/verifier/Owner acceptance, change-driven invalidation,
five dimensions, immutable initial receipt versus current lease and protected
restoration remain distinct. No Communication Core, WorkAssignment or Pass 5 scope.

Seven existing documentation files are consolidated: specification, design,
investigation, client contract, handoff, roadmap and development contract. Final
verification covers local targets/anchors, fences/JSON, history digest, exact file
scope/whitespace and the 23 requested consistency points; exact checked commit and
counts are on Issue #75/draft PR #76. This is documentation/source inspection and
calculation, not implementation, performance, native custody or actual Agent proof.
No new test infrastructure, production operation, provider login or live heartbeat.

### Final cross-document consistency review

These are design-consistency findings against the Owner's 23-point list, not
implementation acceptance. Pending choices remain visibly conditional everywhere.

| Owner check | Consolidated result |
| --- | --- |
| 1 | Five Runtime dimensions in v2.4, design, handoff and client contract; future WorkAssignment remains separate. |
| 2 | ParticipationMode is authenticated/audited Owner-only, persistent across observation/lifecycle changes. |
| 3 | Busy is observed execution, without asserting assignment/progress/authority. |
| 4 | Connector Health and Agent-Context Availability are separate; accessible approval wait is Available + Awaiting input. |
| 5 | Observer connection versus actual context generation separated; B1 unknown-incarnation acceptance remains pending. |
| 6 | Autonomous Machine-local Connector owns heartbeat internally; no heartbeat microservice. |
| 7 | UI closure cannot stop heartbeat; no Agent-host control. G1/G2 evidence still required. |
| 8 | Original Pass 3 Session receipt remains immutable. |
| 9 | Current lease/verifier separate from historical receipt and 24-hour original-operation cutoff. |
| 10 | A1 specifies exact issuance idempotency with canonical fingerprint; transient-ID/cache/retention approval pending. |
| 11 | Issuance/status/signed recovery cannot renew or advance Session authority. |
| 12 | Dedicated presence budgets do not consume or enlarge legacy 30/120, 60/240, 256 allowances. |
| 13 | 100/shared-certificate target is approved future acceptance, not product maximum or measured throughput. |
| 14 | C1 explicitly recommends shared availability failure domain; no new quota before Owner decision. |
| 15 | Capability declarations/verification cannot grant permissions or roles. |
| 16 | Owner publication/acceptance/withdrawal independently authenticated, attributable and audited. |
| 17 | Four approved method profiles use relevant-factor invalidation, with no initial age-only expiry. |
| 18 | Three reported dimensions have independent samples/freshness; current Connection and persistent mode are not 30-second reports. |
| 19 | Operational pruning excludes audit, manifest, verification and authority history. |
| 20 | Protected recovery/epoch/current capture deny restored authority and stale green observations, preserving mode restrictions. |
| 21 | Inward Protocols remain native and platform-neutral; Windows custody/helper is outer. |
| 22 | Linux production Connector explicitly deferred beyond Pass 4 and 1.0; backend/wire conformance retained. |
| 23 | No ProjectRole/RoleAssignment persistence, messaging, WorkAssignment or Communication Core implemented in Pass 4. |

No new executable/native/load/Agent tests were run. Final documentation checks
passed 110 local targets/anchors, one JSON example, fences/whitespace, seven-file
scope, unchanged executable/archive/dependency/deployment trees, the v2.3 digest
and unchanged original Pass 3 client protocol sections. An initial consistency
assertion required an explicit CLOSED statement in the development contract; that
wording was clarified and the checks passed. The 23 rows above record manual
design review, not 23 runtime tests. Exact checked SHA is recorded on GitHub. A1/B1/C1
and explicit Issue release remain blockers, so this table does not release Dot.

## 9. Final approved architecture and implementation preparation

Craig's **Pass 4 Final Architecture Consolidation**, supplied 2026-12-02,
explicitly approves **all nine decisions**: D1–D5, autonomous Connector, A1/B1/C1.
Source instruction SHA-256:
`102590b239a050ff68ffe7bdbfc1eb19d5f25ae48c21bef011be177a0cb04d5d`.
This is provenance of the supplied instructions, not a new approval credential.
No D/A/B/C decision remains unresolved and no material contradiction was found.
Only final Owner review and explicit Issue #75 release remain; Dot/G1/G2/G3 are
not released by this document. This supersedes the pending choices in historical §8.

### Current observations, specification and contract

Starting design head `1681d4094bced9b9559583b428fcbbff05d1929c` was clean.
Re-fetched development remains `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`; Alembic
has one head `20261202_09`. The executable source is unchanged from the previously
inspected Pass 3 baseline. No App Server/schema-generation process, real credential,
provider login, Agent execution, live heartbeat or host/deployment operation ran.
Earlier disposable IPC/DPAPI/native/wire evidence retains its exact original
scope/versions/limits; no new actual integration acceptance is claimed.

Active specification is now **v2.5**. It preserves the exact v2.3 commit/digest and
adds an immutable reference/digest for approved v2.4 at `1681d40`. Normative A1/B1/C1
summaries refer to the detailed client protocol instead of duplicating its whole
serialization. Historical v2.3/v2.4 text is not rewritten. All seven current docs
record nine approved decisions, accepted limits and the still-closed release gate.

The client contract is now the exact presence protocol reference: required fields/
nulls/types, 23-value fingerprint array and deterministic JSON/ASCII encoding,
standard transient UUIDv5 derivations, exact echo/status/error rules, retained
terminal/410 semantics and signed recovery. It separates accepted heartbeat sequence,
signed closed-intent watermark and recovery proof number; their distinct advancement
conditions were made explicit without changing the approved architecture. Existing
Pass 3 protocol sections remain byte-for-byte equivalent after newline normalization.

Bounded Session descriptors contain no raw nonce. Only the ephemeral proof-cache
row retains it while usable; terminal transition redacts it. This makes the approved
no-export requirement implementable: application/trust exports and future logical
PG dump data exclude that cache's raw nonce, preserving schema/history/authority.
The future implementation updates backup fixtures/runbook and tests a synthetic
canary. No deployed backup command is changed by this design task.

### Calculations and accepted limitations

Pure `final-architecture-calculations.py` ran on Python 3.15 using public dummy
identifiers/verifier, standard UUIDv5 and deterministic JSON/SHA-256. It confirms
the 23-field layout/determinism and six capacity cases, not a production client,
nonce protocol test or performance result. Private JSON records instruction digest,
calculated UUID/fingerprint and results. No new package/test framework was added.

Approved capacity stays 100 concurrent Runtimes, all sharing a certificate included:
400 normal issues/minute +200 recovery =600; signed-attempt ceiling 1,200, presence
proof bound 400 plus reserved legacy 256, four open per pair combined. Issuance
retries consume zero additional issue/slots, while still costing HTTP/DB work.
Normal pulse flow remains three SQL scopes, about **20/sec** at 100 Runtimes.
A1's Session descriptor update adds one logical row mutation to the earlier
five-row estimate: now about **six per normal pulse / 2,400 per minute** at 100,
plus pruning/state changes. One Runtime: 5,760 pulses / about 34,560 logical
mutations daily. Historical §7's older 2,000/minute estimate is explicitly superseded
for the final design. WAL/latency/CPU/physical storage still need actual measurement.

Accepted B1 limit: initial Codex actual context generation Unknown/null, separately
from observer reconnect; current Available/Busy can be reported, but required unknown
verification factors remain Inconclusive. Do not implement a speculative witness.
Accepted C1 limit: shared certificate **and installation** admission can be exhausted
by one noisy/compromised Runtime, causing siblings to expire. No Runtime quota/fair
scheduler or availability-isolation claim. This is availability risk only: independent
Runtime identity/key/secret/Session/fence/authorization stay intact. Linux production
Connector remains deferred beyond Pass 4 and Lighthouse 1.0.

### Prepared implementation boundary

The handoff now defines nine dependency-ordered internal slices on one coherent
Dot feature branch/PR: foundation/binding/current-presence schema; Windows custody/
journal/Pass 3 recovery; A1/admission; renewal/current authority; autonomous Codex
Connector; five states/Owner mode; capabilities; assembled UI/restoration/backup;
integrated regression and separately approved actual integration. It names native
values/errors, consuming Protocols, concrete entity constraints/grants, migration
backfill/lifetime rules, exact protocol reference, UI/API/audit behavior, acceptance
and stop conditions. Dot implements approved architecture; it is not delegated
choice of nonce retry, generation witness, quota or extra infrastructure.

### Final 20-point architecture consistency review

This table records manual documentation review, not executable tests.

| Owner check | Final document result |
| --- | --- |
| 1 | D1–D5 approved consistently, with their original limits intact. |
| 2 | Autonomous Machine-local Connector owns internal heartbeat/observer/journal, independent of desktop. |
| 3 | A1 typed fingerprint, exact retry, signed recovery and closed-watermark semantics agree in design/client/handoff. |
| 4 | B1 observer and actual-context identities distinct; initial Codex null/Unknown, no fabricated witness. |
| 5 | C1 certificate/installation availability risk explicitly accepted, without shared authorization. |
| 6 | No Runtime fairness quota, scheduler or authenticated allocation infrastructure. |
| 7 | Presence 750/1,200/400 under the 2026-12-03 amendment; legacy 30/120,60/240,256 unchanged; combined four-open pair cap. |
| 8 | Original Pass 3 authentication, enrollment, Machine trust, secret/key custody, immutable receipt and recovery preserved. |
| 9 | Immutable v2.3 reference/digest unchanged. |
| 10 | Active v2.5 records all approvals; v2.4 also retained immutably. |
| 11 | Owner-only consequential writes, fresh authority, atomic audit and lost-response reconciliation remain. |
| 12 | Five dimensions, observed Busy and persistent Owner mode remain separate; no work inferred. |
| 13 | Capability verification/publication never grants role/permission/Owner authority. |
| 14 | Four-profile change-driven applicability distinct from three-observation freshness/retention. |
| 15 | Protected recovery invalidates stale presence/trust/accepted evidence and preserves mode restrictions. |
| 16 | Linux production Connector deferred beyond Pass 4/1.0; backend Linux/wire tests preserved. |
| 17 | No extra heartbeat microservice, database, rate service or generic orchestration/evidence framework. |
| 18 | No Pass 5 role persistence, messaging or WorkAssignment implementation. |
| 19 | Complete nine-slice handoff, explicit entity/contracts/API/migration/UI/security and acceptance/stop boundaries. |
| 20 | Local target/anchor/JSON/fence/whitespace/scope/history checks run and reported at the final SHA on GitHub. |

At `60d038de14c95511201528c6cb74363318d35c89`, documentation validation passed
**115 local targets/anchors**, **two JSON
examples**, code fences, whitespace, seven-file scope, both immutable history
digests and unchanged original Pass 3 client protocol sections. Six capacity
calculations and the 23-field canonical-array calculation passed. The 20 table
rows above are manual design-review findings, not runtime tests. The exact final
checked commit is recorded on Issue #75 and draft PR #76.

No performance, native custody or actual Agent integration is claimed by this
review. The acceptance matrix still requires real PG/wire/native and separately
approved G2 actual-context evidence. Implementation, G1/G2/G3, production changes
and PR merge remain unauthorized. Stop at Craig's final design-review/release gate.

## 10. Bounded final documentation refinements

Craig's follow-up at documentation baseline `60d038de14c95511201528c6cb74363318d35c89`
authorizes these five-document refinements only. All nine approved architecture
decisions are unchanged; Issue #75 implementation/G1/G2/G3 remain closed. The
roadmap/local development contract need no consistency change and remain untouched.

### A — simultaneous Owner TUI and Connector acceptance

Actual earlier evidence remains two **sequential disposable observer clients**
initializing/reading empty state/rejecting an absent thread and detaching while
the isolated host survived. There was no Owner-operated working TUI alongside
a Connector on a real selected context. No new probe/Agent operation ran here.

G2 now explicitly requires both simultaneously connected to the same selected
App Server/context. Craig can interact normally within the separately approved
activity/time limits, including TUI-owned approvals, while Connector observes
availability/operation independently. It must not intercept/answer/interfere with
approvals, send turns/invoke models/control execution. Connector reconnect must
not disrupt the TUI session; Connector shutdown terminates neither TUI nor host.
Handoff C08 records this as unexecuted G2 acceptance, requiring separate explicit
Craig approval. The sequential probe is not promoted to coexistence evidence.

### B — current generation-evidence wire representation

The current Codex profile has no reliable actual-incarnation evidence. Existing
binding/adapter/environment/observer/sample provenance is sufficient to attribute
its Unknown report; it cannot turn unknown incarnation into known identity.
Adding optional source/method/version/witness fields now would specify unsupported
functionality without a usable source. No extra evidence object is introduced.

The client contract now explicitly defines current wire values: context generation
null, source `unknown`, separate observer UUID and normal bounded provenance.
No `context_generation_evidence` field or known-incarnation payload is defined;
strict undeclared-field handling applies. A future real integration requiring that
evidence needs a reviewed versioned observation-schema/profile revision with only
necessary bounded public attribution/references/digests, no raw/private/provider
data. Design and specification say the same. Required unknown factors remain
Inconclusive, and observer reconnect never proves context replacement. No witness
service or fabricated ID is added. This makes B1's existing limitation precise.

### C — Windows target versus Linux fixture custody

Corrected the client signer row that said Linux used an "approved protected key."
The initial Windows production target is CNG signing, Schannel Machine TLS,
DPAPI journal and pinned helper. Existing Linux software-key/verified-TLS fixtures
prove disposable wire compatibility only, without production credential-custody
assurance. Linux production Connector remains deferred beyond Pass 4 and 1.0;
backend Linux/wire conformance is preserved. The original Pass 3 protocol's key,
signature, enrollment, Machine trust, Session/fencing and recovery guarantees are
unchanged; only this misleading platform description is corrected in its table.

### Operational clarification — limiter state across restart

Reinspected current `_ProofRate` construction and `take()` in
`services/api/runtime_session_api.py`: a fresh instance initializes a locked
monotonic deque and certificate counts in process memory. No persistence is used
for attempt accounting. Historical source observations remain applicable because
development/executable tree is unchanged; proposed presence uses the same documented
process-local approach, not an already implemented presence limiter.

| Control/state | Restart guarantee |
| --- | --- |
| PostgreSQL rolling challenge-issuance windows | Durable; backend restart does not reset issuance accounting. |
| Bounded signed-attempt deque | Process-local; resets on backend restart. No cross-restart rolling-minute attempt ceiling is claimed. |
| Durable proof/intent consumption, Session fence and heartbeat sequence | Remain authoritative and deny replay/obsolete authority; counter reset grants no lease renewal. |

Design, client and handoff verification/operational guidance explicitly distinguish
these guarantees and retain all existing budgets, overload/replay checks and C1
shared-availability risk. No Redis/service/new limiter architecture is introduced.

### Verification and scope

Re-fetched development remains `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`; current
PR baseline/head was `60d038d`. Five existing docs only: investigation, design,
handoff, client contract and specification. The specification stays v2.5, records
the immutable approved v2.5 baseline and preserves v2.3/v2.4 references/digests.
No approved decision changes; the exact client fingerprint/UUID/nonce/counter and
other Pass 3 protocol text stays unchanged, apart from the authorized Linux
fixture wording correction. Final local-link/anchor/JSON/fence/whitespace, scope
and historical/protocol checks are recorded at the final commit on Issue #75/PR #76.
No runtime/native/performance/concurrent-TUI/Agent test or live operation ran.
Stop at final design review; no implementation or gate release is implied.

Refinement checks passed **117 local targets/anchors across the seven-document
package**, **two unchanged JSON examples**, fences/whitespace and the five-file
delta. The nine-row approved decision register and v2.3/v2.4 references/digests are
unchanged. Original Pass 3 protocol text differs only by the authorized Linux
fixture wording; authentication/recovery rules and the exact A1 wire/fingerprint
sections remain unchanged. Roadmap/local contract, executable/archive/dependency/
migration/deployment trees are unchanged. Final exact SHA is recorded on GitHub.
