# Agent Registry Pass 4 — G1 acceptance closure

PR #77, Issue #75. This review supplement maps the approved
[handoff matrix](agent-registry-pass4-handoff.md#4-acceptance-matrix);
it does not replace [append-only verification](agent-registry-pass4-verification.md),
approve a run, or authorize a merge. Source approved at
`37884e117271d619f1036929f2b1d2d8322d74da`. Development advanced to
`b910d173cf21bcb2658334ffd3374e64896ec79b` with the approved PR #76 design
tree at `5efcc2191f69f788c45ad8a07d83be0587b2095a`; it did not change
application code. No history rewrite or import replay is needed.

## Current engineering checkpoint — 2026-12-03

**Remaining automated G1 checks passed** at implementation/test commit
`6d09f5f1be6eb907d2b1779b8addeaf4996f0d36`; see the
[complete final results, scope and log digests](agent-registry-pass4-g1-results.md).
Actual configured Linux/PG/TLS-vault discovery: 451 passed / 456, five Windows-only
skips. Actual Windows native journal/observer: five passed. Windows portable
267/456 (189 explicit skips), frontend 176 and Rust 39 also passed. Four fresh
assembled native/wire cases and all 23 remaining scaling cells passed with exact
cleanup; the original 100/shared/phased 120/900 s proof remains attributed to its
original head. No new 900 s run is claimed. Codex profile 0.173 was Owner-selected
and verified offline. Production policy, migrations, dependencies and deployment
are unchanged by this follow-up.

This is Lead engineering verification, **not Craig's final whole-Pass acceptance**.
**G2 real context/TUI/Owner-native walkthrough and G3 production remain CLOSED.**
No actual model/context, Hello/UAC, production activation, merge or Issue closure
occurred. Scope boundaries in the map below remain explicit rather than being
converted into actual-Agent or production proof.

## Historical packet context

Craig subsequently transferred implementation and acceptance coordination to
**Codex**, freeing Dot for other initiatives. Codex is appending focused changes
to the existing PR from a separate checkout and Lead App identity. G1 remains
incomplete. Craig approved the bounded 600/minute sequence; its short invocation
failed and cleanup was confirmed, so the conditional long invocation was not
started. That short budget is consumed. G2/G3 remain closed; no further native
run or merge is authorized by this document.

Craig then [approved the 750/minute policy amendment](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7391365791).
Current source uses 750 globally/per certificate, with new revision `20261203_19`
from `20261203_17`. This source delta awaits independent review and fresh native
acceptance; historical 600 failure and 750 trial results retain their original
scope. No previous source approval or run approval transfers to this delta.

## Evidence keys

- **PG**: actual isolated PostgreSQL 17.12, restricted runtime role,
  Python 3.15.1, [Codex exact checkpoint `cb3395e6157f7c3bb36c4469420f1fac0ac0309f`](https://github.com/craigholland/lighthouse/pull/77#pullrequestreview-6176170365):
  409 passed / 420, 11 skips. Tests named below are from that checkout unless
  noted otherwise. The test prefix **Sessions** is `tests.test_runtime_sessions_postgres.RuntimeSessionPostgresTests`;
  **Registry** is `tests.test_registry_postgres.RegistryPostgresTests`.
- **Timing**: [`37884e117271d619f1036929f2b1d2d8322d74da`](https://github.com/craigholland/lighthouse/pull/77#pullrequestreview-6176292654),
  fake composition, original exact A1 semantics and no signed replay. Final
  Windows suite 261/423 and 162 fixture skips; not a native execution.
- **Wire**: [`48bc02ca85971ce73c8088fa7addf7931d265d84`](agent-registry-pass4-verification.md#current-windows-journaltls-regression),
  real disposable Caddy/PG and protected Windows client plus Linux protocol
  client. Four withheld Session replies, one signed heartbeat recovery,
  separated keys, loopback-only Caddy, exact cleanup. This is not proof of
  current provider, Machine sleep, or production key custody under load.
- **Restore**: [actual protected recovery application](agent-registry-pass4-verification.md#protected-pass-4-recovery-application)
  relative to `0ec114d281f0bb846235ec5069d32b15b0b519f3`; its named actual
  dump, protected high-water/gap, new-ordinal, Draining and no-restore
  scenarios were retained in the PG suite. Exclusion canary documented
  [separately](agent-registry-pass4-verification.md#capability-evidence-chain-owner-visibility-and-cache-exclusion).
- **Desktop**: [binding, typed receipt, capability source and frontend checkpoint](agent-registry-pass4-verification.md#exact-prefill-applicability-and-native-integration-binding)
  relative to `57b7855da583dc32789796edbb21fc45274a7fe4`: 176 frontend,
  build, 24 Rust; [independent review at the published `de909111c9341bc5d938af508fb97f7fe291d589`](https://github.com/craigholland/lighthouse/pull/77#discussion_r4789329930)
  repeated desktop and 15 operator tests. No Hello, UAC, or actual Agent walkthrough.
- **Closure**: focused cases listed in this change, run against the exact
  test source delivered with this document. The PR checkpoint records the
  resulting commit. A fresh worker pool means a new app and database pool
  on the same disposable PostgreSQL database, not a host restart.
- **Lead closure**: Codex's additional test-only checkpoint, recorded in the
  [verification log](agent-registry-pass4-verification.md#codex-takeover-focused-transaction-boundaries).
  These use actual isolated PG/signatures or deterministic observation input,
  not a native helper, TLS expiry, provider, or load run.

- **Final G1**: [final engineering results](agent-registry-pass4-g1-results.md), actual configured regression, native crash/stall/observer and four assembled cases, plus 23 remaining capacity cells. This supersedes earlier unexecuted G1 checkpoints, while retaining their original failures and limits.

## Matrix: what the evidence establishes and what it does not

| Case | Existing or newly checked evidence | Remaining assertion or boundary |
| --- | --- | --- |
| C01 | PG, signed binding/echo and selection in `test_signed_presence_renewal_and_recovery_close_without_replay`. **Final G1:** Actual-PG same-Agent distinct and duplicate current-context API cases; swapped expected revision rejected; compiled native wrong-context peers never select a fallback. | Actual selected provider contexts remain G2. |
| C02 | Timing and Wire: exact lost-result reconciliation; owned-channel cleanup. **Final G1:** Actual suspended owned helper terminated within its deadline, independent witness survived; protected-client restart/recovery and exact teardown passed. | Repeat actual App Server/TUI host independence in G2. |
| C03 | No actual loaded context test. | G2 only: exact selected loaded context and provenance versus stored but unloaded. |
| C04 | Synthetic timeout/disconnection projections are useful C06 evidence, not G2. | G2 only: actual selected context loss while Connector still reports health. |
| C05 | Model/renderer support for Awaiting input is O01 evidence. | G2 only: actual TUI-owned approval/input, no Connector response. |
| C06 | Timing, `test_observer_timeout_never_delays_pulses_or_invents_incarnation`; staged `test_owned_metadata_socket_never_answers_approval` synthetic peer. **Final G1:** Actual pinned helper: unsupported version, EOF, duplicate-field payload, foreign context, unknown state, duplicate flags and unrelated notification controls; no approval response or fallback. | Actual provider loss remains G2; no raw content retention or real Agent claim. |
| C07 | Timing synthetic independent scheduler; Wire uses no desktop; actual PG expiry after interruption. **Final G1:** Integrated disposable Caddy/PG lease plus blocked actual Windows observer: three signed renewals, live lease, worker runs without a desktop, independent host stand-in alive after stop. | Actual desktop/TUI/host walkthrough remains G2. The synthetic one-second scheduler is not nominal-capacity evidence. |
| C08 | Sequential disposable observers do not count. | G2 only: simultaneous Owner TUI/Connector on the same selected context; no disruption/approval interception/Agent control. |
| S01 | Wire enrollment and exact signed Session/secret cases; PG Session tests retain verifier, fence and single active slot. | Reuse for synthetic enrollment/transport; no actual Agent enrollment approval. |
| S02 | PG Sessions `test_signed_presence_renewal_and_recovery_close_without_replay` and Wire: one current renewal, immutable original receipt and separate signed inspection. | No full-load claim. |
| S03 | PG Sessions `test_busy_historical_session_renews_after_original_receipt_cutoff`: seeded 25-hour-old receipt, operation 410, live Busy lease separately renews. | Real busy Agent interval is G2; seed is not a 25-hour observation. |
| S04 | Closure expands Sessions `test_presence_expiration_is_rechecked_after_real_registry_lock_wait` and `test_signed_presence_renewal_and_recovery_close_without_replay`: fresh PG expiry denies late signed heartbeat, child issuance and pre-issued inspection; immediately before expiry not missed; at expiry no grace. | Physical host sleep is S11, not proved here. |
| S05 | Lead closure Sessions `test_presence_certificate_expiry_is_rechecked_after_real_lock_wait` and `test_presence_nonce_expiry_is_rechecked_with_live_lease_after_real_lock_wait`: independently cross authoritative certificate and original proof deadlines while waiting on the real Registry lock; no renewed lease, observation or audit. Existing Session-create and Owner fence lock tests retained. | Certificate case seeds authoritative DB expiry metadata; it does not establish actual TLS/DER expiration. No host clock change. |
| S06 | Closure revoked-leaf case plus Lead closure `test_presence_settlement_rechecks_key_revocation_after_public_key_read` and `test_presence_settlement_rechecks_closed_association_after_public_key_read`: committed authority changes between signature lookup and final settlement deny the signed pulse and recovery. Existing alternate-certificate isolation retained. **Final G1:** Actual established TLS connection rejected originating-leaf revocation, with an unrelated certificate positive control; existing SQL authority races retained. | Disposable ingress proof only; no production revocation or cutover. |
| S07 | Closure Sessions `test_competing_signed_heartbeats_accept_one_sequence_without_second_renewal` and `test_presence_exact_issuance_and_charge_survive_fresh_worker_pool`; existing exact typed mismatch and no replay tests. | Attempt deque reset is separately deterministic in S14; fresh pool is not OS restart. |
| S08 | Closure exact Session replacement orderings; Lead closure `test_rotation_activation_fences_prechecked_heartbeat`, `test_heartbeat_does_not_rebase_preapproved_rotation` and the corresponding two migration cases. Real signed candidate proof and atomic activation run in both orders relative to the original signed heartbeat; one open association and no automatically created successor Session. | These are isolated PG/signature races, not production key migration. |
| S09 | Closure Runtime suspend/reactivate; Lead closure `test_presence_settlement_rechecks_parent_agent_suspension_after_public_key_read` and `test_presence_settlement_rechecks_machine_retirement_after_public_key_read` additionally deny old signed heartbeats and recovery after these parent cascades commit. Existing lifecycle/audit rollback retained. | No actual Machine or Agent is suspended or retired; the fixture does not claim every lifecycle cross-product. |
| S10 | Wire lost committed response; Timing lost signed acknowledgement; PG original result compares exact receipt; Closure recovery-first child with no original commit. **Final G1:** Actual pre-/post-commit heartbeat wire faults, original committed receipt recovery without renewal, delayed old proof rejection; protected client/Linux control retained superseded original Session receipt. | Fault injection is test-owned; no production packet loss or fault was induced. |
| S11 | Wire reports protected journal/helper restart and non-replay; Timing codec and recovery tests. **Final G1:** Actual DPAPI journal crash after durable staging before promotion retained last valid state on pinned-helper restart; fresh protected-client recovery reopened exact original Session/heartbeat state. | Physical sleep/restart and actual host/UI walkthrough remain G2; KEVEN was not slept/restarted. |
| S12 | Wire reports Schannel/CNG and separate software-key Linux TLS, route/header/CA checks, unpublished DB/listeners. | Do not substitute for production ingress trust; explicit established-leaf denial belongs to S06. |
| S13 | Historical trial passes and failed 600 proof remain recorded below. Owner approved the 750 issuance amendment; source/SQL/contract implementation is prepared. **Final G1:** All 24 scale/certificate/start cells have scoped evidence: 23 fresh cells at 6d09f5f plus original 100/shared/phased short/900 s proof at e1d2573; all healthy, zero pending/429, worst fresh p99 3.9555 s, exact cleanup. | Smaller cells are 10 s smoke checks; three 100 cells are 120 s. The retained 900 s proof is not relabeled as executed on the newer head. Software-signed load is not Windows production custody under load. |
| S14 | Closure `test_presence_attempt_restart_does_not_reset_or_borrow_legacy_budget`; PG `test_presence_issuance_exact_retry_costs_no_charge_at_capacity`, wrong-route 422 and rollback/clock witness; domain 400/four caps. **Final G1:** Actual 750-issuance shared-certificate saturation: 25 noisy synthetic Runtimes, victim typed 429 then post-expiry 401 without grace, eight reserved legacy inspections. Existing class/pair boundary, malformed-route and restart guards retained. | The 656 upper bound follows 400/256 class caps, not a measured 656-live-proof load. No fairness or sibling availability isolation is claimed. |
| S15 | PG exact retries at cap/concurrent duplicates and Closure fresh-worker committed-response recovery. Lead closure `test_failed_issuance_transaction_leaves_no_charge_or_descriptor` injects failure after actual SQL proof/charge writes; rollback leaves neither descriptor, proof nor admission rows, then an exact retry commits once. **Final G1:** Actual SQL pre-commit rollback/no-charge and stable exact retry; actual after-commit recovery-issuance reply loss returned the same retained proof UID without another charge. | Pre-commit issuance is a real persistence-fault witness; it is not described as a physical dropped network packet. |
| S16 | Closure recovery-first and finite namespace tests; Lead closure `test_expired_recovery_child_advances_once_after_lost_issuance_reply`: exact committed child descriptor is stable, genuine short proof expires with Session still live, only the next child replaces it, old child detail expires and recovery does not advance heartbeat sequence. R01 dump exclusion. **Final G1:** Actual expired-child finite advancement plus lost recovery-issuance wire reply/exact identity recovery; original nonce absent from current public metadata and actual dump cache exclusions. | Current metadata/dump coverage only; no generic export subsystem or new endpoint is implied. |
| S17 | PG Sessions `test_signed_presence_renewal_and_recovery_close_without_replay`: committed original returns exact result; signed recovery defeats an issued delayed original. Closure covers never-issued parent; Timing protects journal A1 identity/no replay. | Reuse these exact orderings; no actual Agent activity involved. |
| J01 | Wire and staged Windows `test_windows_runtime_journal`/ `journal.ps1`: DPAPI entropy/tamper, ACL/reparse checks and independent process exclusion. **Final G1:** Actual Windows crash at flushed-stage/before-promotion fault point; pinned uninstrumented reader retained last committed DPAPI state and ignored orphan stage; explicit next replacement succeeded. | Fault point exists only in the disposable child copy; production source is not instrumented. |
| J02 | Timing synthetic bounded transport/null replay; Wire signed recovery after withheld responses. **Final G1:** Actual owned native helper suspended; deadline aborted and confirmed exit, exclusive journal reopened; independently owned witness stayed alive. | No installed Agent host was suspended or killed. |
| P01 | Wire non-exportable Windows native signer/journal and Linux verified TLS protocol only; backend contracts platform-neutral. | Native mismatch/missing runtime no-fallback cases not all rerun; Linux production Connector/custody expressly deferred. |
| O01 | PG signed Busy and Idle; Timing fake Awaiting input state and independent sample ages. | Actual provider state distinctions G2 only; does not establish external execution authority. |
| O02 | Initial Codex observation policy has no inferred goal pause; evidence remains Unknown/unsupported. | Actual real adapter unavailable/paused contrast is G2; require explicit supported evidence in generic conformance, not simulated Agent control. |
| O03 | Registry typed mode path tests and Restore Draining hold/preservation; Desktop exact mutation/reconciliation. **Final G1:** Actual PG preserves complete Draining mode/version/attribution through rebind, replacement/new Session, reactivation, rotation and migration in both heartbeat orderings. | Native lost-receipt UI/Hello walkthrough remains G2; no external work control. |
| O04 | Timing frozen delay/reopen/before-transport and independent freshness; Closure actual PG expired vs live lease and stale independent samples. | Fresh Connector confidence does not refresh stale context; reuse these cases. |
| O05 | Desktop five separate labels and PG Busy historical test; none creates WorkAssignment/role ownership. | Synthetic UI/model proof, not an actual Agent walkthrough. |
| O06 | Timing unknown incarnation at observer reconnect; PG known factor projection omits unsupported actual generation. | G2 honest Unknown limitation; do not fabricate known actual context evidence. |
| M01 | PG publication/provenance retained. Lead closure `test_observation_allows_eight_combined_claims_but_rejects_nine` and `test_observation_accepts_exactly_four_kib_and_rejects_one_byte_more` check the actual typed observation at both exact boundaries, including combined proposal/report count. | Deterministic wire-model input; no claim that a proposal is published authority. |
| M02 | Same PG Registry selector: exact FKs/CAS, immutable history and denied direct writes. **Final G1:** Actual competing freshly approved Owner publications yield one 200 and one 409, one revision and one success audit; existing exact-FK and scoped-selector negatives retained. | No actual Agent declaration or external evidence fetch. |
| M03 | PG Registry `test_capability_verification_preserves_history_and_refuses_old_pass_after_failure`: exact record owner, producer/verifier, fresh audit. | No actual Agent attestation; G2 for real demonstrations. |
| M04 | Closure `test_profile_scope_changes_and_superseding_nonpasses_remain_distinct`; structural PG result tested at 25 hours, unchanged authority remains applicable; independent original Session 410 remains S03. **Final G1:** Fixed-profile native factor comparisons and real-store applicability/history tests retained; all required-factor changes and unsupported Unknown semantics remain distinct. | Actual unsupported incarnation stays Inconclusive in G2; no fabricated known-generation evidence or unsupported factor combinations. |
| M05 | Closure PG verification head explicitly displays newer failed result before withdrawal; offline checks distinguish unsupported/inconclusive. **Final G1:** Actual PG later failed, unsupported and inconclusive heads suppress old green; older imported pass refused. | No capability grants permissions; actual demonstration remains G2. |
| M06 | No actual Agent capability acceptance run. | G2 only: exact bounded criterion and public approved-operation provenance. |
| M07 | PG same Registry selector: old import refused, withdrawal append-only, receipt and audit; PG signed exact prefill tests. **Final G1:** Actual PG distinct criterion B pass leaves criterion A inconclusive; old A pass import refused; withdrawal/history/Owner-prefill tests retained. | No remote evidence runner or Agent self-certification. |
| R01 | Restore actual dump/cache exclusion and historical restore; PG `test_restored_backup_cannot_revive_old_authority`. | Reuse disposable evidence; production restore excluded. |
| R02 | Restore + PG `test_exceptional_recovery_without_restore_retires_populated_runtime_trust`; mode fail-closed `test_missing_mode_holds_draining_and_records_exact_gaps`. | Interactive reactivation/verified Owner recovery stays gated; routine login/logout is not evidence of active recovery. |
| R03 | `test_runtime_trust_inventory`: exact digest, wrong binding/version/oversize holds; protected Operator PG rollback and exact receipt. | Actual private operator/Hello/UAC path with lost reply requires separate approval, not a replay of recovery. |
| R04 | Restore actual post-backup high-water and exact missing UID/digest gaps, no reconstructed history or automatic clearance. | Reuse this scoped evidence. |
| U01 | Desktop typed read-only status and renderer expiry tests; Timing freshness regression prevents old samples regaining freshness. | Actual Owner walkthrough G2; synthetic renderer/native tests do not establish that. |
| U02 | Desktop native exact digest and renderer uncertainty hold/read, PG scoped operation receipt. | No interactive Hello/UAC or actual Agent history walkthrough. |
| A01 | Existing transactional rollback and dump evidence. Lead closure `test_observation_pruning_preserves_nonempty_audit_and_authority_history`: actual signed renewal prunes 262 seeded rows to 256, removes old rows and preserves every row in six nonempty audit/Session/operation/key/certificate/integration tables; no pulse audit. **Final G1:** Actual observation pruning preserves populated audit, Session, operation, key, certificate, integration, manifest, revision and verification tables byte-for-byte. | Capability rows are explicit valid historical SQL fixtures; publication/provenance are separately exercised through real Owner services. No production retention claim. |
| A02 | Earlier exact-head source review PG/Timing and staged desktop/wire above; Closure affected cases only. **Final G1:** Final configured PG/TLS-vault suite, Windows native, portable/frontend/Rust checks, four assembled cases and 23 fresh capacity cells passed; exact versions/source/scopes/log digests recorded. | Actual context/TUI/Owner walkthrough is still G2. Production activation is G3 and was not performed. |

**G2/G3 remain closed.** Authorized G1 fakes/PG cannot discharge C03/C04/C05/C08/M06
or actual-host portions of shared rows. G3 production identity/deployment/provisioning,
real credentials and infrastructure changes are not in this matrix.

## Reviewed 600 execution packet — short invocation consumed

The packet below was approved and executed once at `0dc5b99`. Its short case
failed; the conditional long case did not run. See the
[actual result](agent-registry-pass4-verification.md#approved-600minute-short-diagnostic-fail-conditional-long-run-not-started).
The preserved packet is historical scope, not authority to repeat a case or
start the long run after that failure.

**Recommendation:** authorize only a staged measurement at the restored 600 profile
first, not a blind rerun or open-ended matrix release. Earlier 600 100/shared
synchronized and phased runs reached rolling-window exhaustion; the separate
interruption and older no-subtype 503s stay distinct. At 15 s and 50% recovery, 100
Runtimes use a nominal **600** issues per rolling minute; even the successful 750
short run measured **601**. A 600 pass is not predicted. The present fixture
owns the bounded WSL hold before boot/path readiness, records the exact first
guard/window branch, retains per-attempt deadlines, accepts bounded drain only
for started work, and independently verifies cleanup. A typed rolling-window
failure would now establish a concrete 600 sizing limit on corrected code; a
setup/clock failure would remain inconclusive about capacity. No clock correction,
limits change, policy switch, clearance/grace, or generic/signed retry is proposed.

**Source and command:** use the immutable final PR head carrying this document
(record the exact SHA from the Issue checkpoint and reverify `git rev-parse HEAD`
and clean status; no rebase or source edit). KEVEN isolated checkout, Python
3.15.1, already-configured Ubuntu-22.04 WSL mirrored mode, local
`lighthouse-dot69-restore-verifier:local`, reviewed dependency overlay and pinned
Caddy 2.11.9/PostgreSQL 17.12. No new image pull or host/environment setup. Use only
the existing disposable dependency directory as `$d`. Following the ownership
transfer, Codex executes from its own isolated checkout and existing Python
environment; Dot's checkout is not used or modified. The application, native
helpers and capacity driver are unchanged by Codex's test/document checkpoint.
The recorded source was clean `0dc5b99`; publication of subsequent evidence is
not another execution release. The approved first invocation requested
requests **one** command, with no overlap:

```powershell
$py = '.venv/Scripts/python.exe'
$d = Join-Path $env:TEMP 'lh-dot73-16a229fe5cca467387c045f7e56bc5e6/deps'
& $py -B -W error::ResourceWarning -m tests.runtime_wire.run --distribution Ubuntu-22.04 --python-image lighthouse-dot69-restore-verifier:local --deps $d --capacity 100 --capacity-certificates shared --capacity-starts phased --capacity-reuse-tls --capacity-diagnostic --capacity-seconds 120
```

| Candidate stage | Required counts (heartbeat / recovery / legacy) and disposition |
| --- | --- |
| One 100/shared/phased/reused 120 s, at 600 | **800/400/8**, 100 healthy at end, zero pending and unfinished, p99 issue-to-commit under 5 s, exact receipts/immutable original authority, high-water ≤600 in both scopes and legacy progress under reserved limits. Report typed 429 counts and actual lease/recovery outcomes, not just p99. Stop on first unexpected result. |
| Conditional 100/shared full 900 s | **6,000/3,000/60**, same gates; exact command above changing only `--capacity-seconds 900`. Not authorized here; Craig would have to include it explicitly and the 120 s run must pass every assertion with cleanup. |
| Remaining qualifying healthy topology coverage | At 600 the actual prior bounded cells are 1/shared/synchronized 10 s (1/1/1), 5/separate/phased 10 s (5/3/1), 25/shared/synchronized 60 s (100/50/4), 10/separate/synchronized 60 s (40/20/4), 50/shared/phased 60 s (200/100/4), 100/separate/phased 60 s (400/200/4); see [capacity history](agent-registry-pass4-verification.md#real-transport-capacity-driver-and-initial-smoke) and [follow-up](agent-registry-pass4-verification.md#capacity-matrix-follow-up-and-connector-admission-handling). They neither cover all topologies nor transfer to 750 or prove target acceptance. Propose 60 s per missing smaller cell with the same command, setting `--capacity N --capacity-certificates {shared\|separate} --capacity-starts {phased\|synchronized} --capacity-seconds 60`, omit `--capacity-diagnostic` (only supported for 100/120 or 900). Four rounds yield **4N/2N/4**; for N=1/5/10/25/50 this is **4/2/4, 20/10/4, 40/20/4, 100/50/4, 200/100/4**. Missing cells (certificate/start): **1:** shared/phased, separate/synchronized, separate/phased; **5:** shared/synchronized, shared/phased, separate/synchronized; **10:** shared/synchronized, shared/phased, separate/phased; **25:** shared/phased, separate/synchronized, separate/phased; **50:** shared/synchronized, separate/synchronized, separate/phased. For **100**, after the primary candidate above, the outstanding shared/synchronized and separate/synchronized cells would use that same 120 s diagnostic with their indicated flags (**800/400/8** each). No further 900 s cases without review. Each cell is a separately reviewed invocation; later cells need complete prior pass and cleanup, not automatic progression. |
| Intentional C1 saturation is a separate negative control | Current healthy driver does not offer this scenario. Before any execution, review a test-only fixture plan with two named synthetic siblings sharing the cert, one separate reserved legacy positive control, owned exact signed traffic, 600 charges within one rolling minute, and observe a denial/missed-lease outcome on the sibling without any grace. Specify a separate exact command, authorized count, time and cleanup after that fixture exists; do not use a real shared cert or conflate with healthy p99. |

**Bounds and cleanup:** existing 120 s setup, one initial 30 s readiness capped by
the remaining setup budget, ordinary ≤10 s readiness/path calls, +5/+9 s
issuance and 8 s signed/socket ceilings, no starts at or after cutoff. Drain at
most 20 s only for already-started work; cleanup at most 60 s. Outer measured
bounds 140/200/980 s for 60/120/900 s, excluding separately bounded setup. Keep
600 global/per-cert, 1,200 attempts, 400 presence proofs and four per pair; legacy
30/120 issuance, 60/240 attempts and reserved 256 open unchanged. On first
unexpected result preserve primary error and partial measurements, correlated
scope/stage/count/time witness and any cleanup unknowns, cancel exact workers,
then stop. No repeat or next cell after failure/unconfirmed cleanup. Record
exact fixture ID, loopback port, actual versions/commit, clocks as sampled,
bounded counts/latencies, and verify exact temporary CNG keys/leaves, WSL hold,
Docker containers/networks, Windows/WSL listeners and TLS workspace absent;
compare **same-run** read-only firewall digest. An indeterminate loopback probe
is not inventory evidence. No global cleanup or firewall action.

**Remaining native constraints:** prior Wire results remain scoped pass evidence.
If a new pinned protected-path control is needed by Codex, the existing disposable
command is the same prefix with `--journaled-client` in place of all capacity
flags. Require one isolated invocation, two synthetic clients, one enrolled
Windows bound Runtime, exact recovered four lost creation/replacement replies and
one lost heartbeat, signed reads only for reconciliation, actual Caddy and
independent positive cleanup above. Its old non-capacity runner does not have the
capacity outer setup/drain/cleanup enforcement; do not release a new invocation
until Codex reviews exact finite outer setup/run and ≤60 s teardown ownership
for this path. J01 interruption, J02 intentional helper stall, C07 UI-closed
observer hang, S06 established-leaf and S11 sleep cases do not yet have exact
reviewed runnable fixture packets. Preserve the listed missing assertions; use
fixture-owned stand-ins, no installed Agent or physical host changes, and report
exact command/resource list for each before requesting separate approval. This
proposal does not expand to G2/G3 or grant Hello/UAC.

## Capacity decision after the approved 600 run

**Owner-approved policy, 2026-12-03:** Craig approved the Lead recommendation for a presence issuance
ceiling of **750 per rolling minute, both globally and per certificate**, while
retaining the 100-Runtime/15-second/50%-recovery acceptance workload. That workload
is 600 new issuances/minute: 750 provides 150 additional slots, or 25% headroom
over nominal demand (80% utilization). Existing passing 750 trial history supports
the candidate; it does not validate today's source or release native execution.
The [Owner approval record](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7391365791)
supersedes the earlier trial-only decision for current implementation.

The fresh 600 run failed with actual global-window exhaustion despite bounded
exact-intent retries. There is no demonstrated clock, duplicate-charge or
proof-slot defect to fix by another equivalent retry. A retry-tail limitation
is documented separately, with no claim that correcting it resolves this target.
One failed schedule does not prove 600 mathematically incapable; it does show
that the current profile has not met acceptance under the approved workload.

| Reviewed choice | Concrete consequence |
| --- | --- |
| 750 candidate — APPROVED | Codex updates authoritative policy/client/design text and application/SQL/ORM bounds together, with a new forward revision and focused offline/actual-PG boundary and rollback checks. No runtime 600/750 toggle, history rewrite or production migration. Preserve existing charges and all unrelated limits. |
| Retain 600 — not selected | Would leave the full 100-Runtime target unaccepted and require bounded fairness investigation or a separate workload decision. Another backoff tweak or identical run was not established as a resolution. |

For the recommended candidate, preserve 1,200 signed attempts, 400 presence proof
slots, four combined proofs per Runtime/certificate, legacy 30/120 issuance and
60/240 attempts with 256 reserved proof slots, one-use nonces, exact issuance,
signed recovery, original deadlines, leases, cadence and required counts. Keep
the original denial/replay/clock/rollback tests and adapt only their explicit
issuance boundary. Add public fixture-tag output and diagnose the conservative
retry tail without extending any approved timeout or asserting an unproved fix.

With the policy decision approved, Codex owns implementation and obtains review
of the actual delta. Any renewed native proof needs a fresh exact-head packet;
this failed run does not release one. G2/G3 remain closed and production remains
unchanged. Craig retains acceptance and merge authority.
