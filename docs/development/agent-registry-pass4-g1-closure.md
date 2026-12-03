# Agent Registry Pass 4 — G1 acceptance closure

PR #77, Issue #75. This review supplement maps the approved
[handoff matrix](agent-registry-pass4-handoff.md#4-acceptance-matrix);
it does not replace [append-only verification](agent-registry-pass4-verification.md),
approve a run, or authorize a merge. Source approved at
`37884e117271d619f1036929f2b1d2d8322d74da`. Development advanced to
`b910d173cf21bcb2658334ffd3374e64896ec79b` with the approved PR #76 design
tree at `5efcc2191f69f788c45ad8a07d83be0587b2095a`; it did not change
application code. No history rewrite or import replay is needed.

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

## Matrix: what the evidence establishes and what it does not

| Case | Existing or newly checked evidence | Remaining assertion or boundary |
| --- | --- | --- |
| C01 | PG, signed binding/echo and selection in `test_signed_presence_renewal_and_recovery_close_without_replay`. | Two separately selected Runtime contexts for the same Agent: prove swapped/wrong-environment/duplicate contexts do not select the first stored thread. Actual contexts G2. |
| C02 | Timing and Wire: exact lost-result reconciliation; owned-channel cleanup. | Real bounded stop/hang must leave a second independently owned stand-in alive if not covered by existing helper exit witnesses; actual host independence repeats in G2. |
| C03 | No actual loaded context test. | G2 only: exact selected loaded context and provenance versus stored but unloaded. |
| C04 | Synthetic timeout/disconnection projections are useful C06 evidence, not G2. | G2 only: actual selected context loss while Connector still reports health. |
| C05 | Model/renderer support for Awaiting input is O01 evidence. | G2 only: actual TUI-owned approval/input, no Connector response. |
| C06 | Timing, `test_observer_timeout_never_delays_pulses_or_invents_incarnation`; staged `test_owned_metadata_socket_never_answers_approval` synthetic peer. | Exact unsupported protocol/schema, malformed/foreign-event and EOF combinations not all witnessed; no fallback or raw payload is permitted. |
| C07 | Timing synthetic independent scheduler; Wire uses no desktop; actual PG expiry after interruption. | Integrated disposable desktop-closed + bounded observer hang needs an explicit pulse/lease receipt and owned-stop witness, not two unrelated fakes. Actual walkthrough G2. |
| C08 | Sequential disposable observers do not count. | G2 only: simultaneous Owner TUI/Connector on the same selected context; no disruption/approval interception/Agent control. |
| S01 | Wire enrollment and exact signed Session/secret cases; PG Session tests retain verifier, fence and single active slot. | Reuse for synthetic enrollment/transport; no actual Agent enrollment approval. |
| S02 | PG Sessions `test_signed_presence_renewal_and_recovery_close_without_replay` and Wire: one current renewal, immutable original receipt and separate signed inspection. | No full-load claim. |
| S03 | PG Sessions `test_busy_historical_session_renews_after_original_receipt_cutoff`: seeded 25-hour-old receipt, operation 410, live Busy lease separately renews. | Real busy Agent interval is G2; seed is not a 25-hour observation. |
| S04 | Closure expands Sessions `test_presence_expiration_is_rechecked_after_real_registry_lock_wait` and `test_signed_presence_renewal_and_recovery_close_without_replay`: fresh PG expiry denies late signed heartbeat, child issuance and pre-issued inspection; immediately before expiry not missed; at expiry no grace. | Physical host sleep is S11, not proved here. |
| S05 | Closure real Registry lock expiry; PG Sessions `test_create_resamples_proof_expiry_after_real_registry_lock_wait`; Registry `test_registry_lock_serializes_separate_runtime_connections` and final Owner fence expiry tests. | Independent presence certificate and nonce-deadline crossing the *settlement* lock wait are not inferred from Session-create proof expiry. |
| S06 | Closure Sessions `test_presence_settlement_rechecks_revoked_leaf_after_public_key_read`; PG `test_exact_active_key_revocation_retires_lease_and_returns_runtime_to_pending` and `test_leaf_revocation_does_not_revoke_alternate_certificate_or_rebind_original_session`. | Prove continued established TLS can reach an unrelated positive control but not settle under the revoked leaf; closed association, suspended parent and key cases are not all run through the signed presence endpoint. |
| S07 | Closure Sessions `test_competing_signed_heartbeats_accept_one_sequence_without_second_renewal` and `test_presence_exact_issuance_and_charge_survive_fresh_worker_pool`; existing exact typed mismatch and no replay tests. | Attempt deque reset is separately deterministic in S14; fresh pool is not OS restart. |
| S08 | Closure Sessions `test_heartbeat_commit_does_not_rebase_preapproved_replacement` and `test_replacement_commit_fences_prechecked_old_heartbeat`; PG rotation/migration transition tests. | Full key-rotation and migration winner-order cross-cases with a prechecked signed heartbeat remain open. |
| S09 | Closure Sessions `test_presence_settlement_rechecks_suspension_and_reactivation_after_public_key_read` plus PG `test_machine_suspension_retains_history_and_retirement_revokes_and_closes` and Runtime audit rollback. | Retirement/parent/machine versus prechecked heartbeat races are not the same as the Runtime suspend/reactivate case. |
| S10 | Wire lost committed response; Timing lost signed acknowledgement; PG original result compares exact receipt; Closure recovery-first child with no original commit. | Superseded accepted receipt and real wire delivery dropped *before* commit are not established by after-commit transport or recovery-first PG evidence. |
| S11 | Wire reports protected journal/helper restart and non-replay; Timing codec and recovery tests. | Machine sleep/restart and no competing Session afterwards needs a separate disposable-machine packet; do not sleep/restart KEVEN under this task. |
| S12 | Wire reports Schannel/CNG and separate software-key Linux TLS, route/header/CA checks, unpublished DB/listeners. | Do not substitute for production ingress trust; explicit established-leaf denial belongs to S06. |
| S13 | See scope and proposed runs below. 750 trials are historical, not 600 acceptance. | Full target 600 healthy matrix and qualifying missing topology cells; no policy change. |
| S14 | Closure `test_presence_attempt_restart_does_not_reset_or_borrow_legacy_budget`; PG `test_presence_issuance_exact_retry_costs_no_charge_at_capacity`, wrong-route 422 and rollback/clock witness; domain 400/four caps. | Intentional C1 sibling expiry with positive legacy control and exact 656 aggregate/no grace needs its own reviewed fixture scenario. A policy counter test is not load. |
| S15 | PG exact retries at cap and concurrent duplicate/clock rollback; Closure fresh worker returns exact original descriptor and one charge. | Before-commit issuance with failed transaction must be distinguished from a lost committed reply; recovery before original issuance S17 is a separate check. |
| S16 | Closure `test_presence_recovery_closes_never_issued_parent_and_prunes_terminal_detail`: stable child retry, live-child conflict, terminal nonce-free and old detail expired; counter/max and UUIDv4 isolation in `test_intent_recovery_and_sequence_limits_never_wrap_or_reuse_uuid_namespace`. R01 dump exclusion. | Explicit prior child expiry → next child, transport loss during recovery issuance, and application public export nonce canary not implied by the bounded PG/codec checks. |
| S17 | PG Sessions `test_signed_presence_renewal_and_recovery_close_without_replay`: committed original returns exact result; signed recovery defeats an issued delayed original. Closure covers never-issued parent; Timing protects journal A1 identity/no replay. | Reuse these exact orderings; no actual Agent activity involved. |
| J01 | Wire and staged Windows `test_windows_runtime_journal`/ `journal.ps1`: DPAPI entropy/tamper, ACL/reparse checks and independent process exclusion. | Crash injected between temp write and atomic promotion must retain last valid version on exact restart. No helper/OS execution now. |
| J02 | Timing synthetic bounded transport/null replay; Wire signed recovery after withheld responses. | Deliberately stalled actual disposable helper + bounded termination + unrelated witness process survives; not Agent host proof. |
| P01 | Wire non-exportable Windows native signer/journal and Linux verified TLS protocol only; backend contracts platform-neutral. | Native mismatch/missing runtime no-fallback cases not all rerun; Linux production Connector/custody expressly deferred. |
| O01 | PG signed Busy and Idle; Timing fake Awaiting input state and independent sample ages. | Actual provider state distinctions G2 only; does not establish external execution authority. |
| O02 | Initial Codex observation policy has no inferred goal pause; evidence remains Unknown/unsupported. | Actual real adapter unavailable/paused contrast is G2; require explicit supported evidence in generic conformance, not simulated Agent control. |
| O03 | Registry typed mode path tests and Restore Draining hold/preservation; Desktop exact mutation/reconciliation. | Explicit Draining through all rebind/new Session/reactivation permutations and native lost receipt need integrated assertions; no implication of work control. |
| O04 | Timing frozen delay/reopen/before-transport and independent freshness; Closure actual PG expired vs live lease and stale independent samples. | Fresh Connector confidence does not refresh stale context; reuse these cases. |
| O05 | Desktop five separate labels and PG Busy historical test; none creates WorkAssignment/role ownership. | Synthetic UI/model proof, not an actual Agent walkthrough. |
| O06 | Timing unknown incarnation at observer reconnect; PG known factor projection omits unsupported actual generation. | G2 honest Unknown limitation; do not fabricate known actual context evidence. |
| M01 | PG Registry `test_capability_publication_is_scope_bound_audited_and_compare_and_set`, typed DTO and PG signed proposal provenance. | Explicit exactly eight vs nine and 4 KiB vs over-limit observation input coverage not claimed by manifest publication. |
| M02 | Same PG Registry selector: exact FKs/CAS, immutable history and denied direct writes. | Adjacent publication contention and cross-scope identity not inferred from the sequential stale-CAS branch. |
| M03 | PG Registry `test_capability_verification_preserves_history_and_refuses_old_pass_after_failure`: exact record owner, producer/verifier, fresh audit. | No actual Agent attestation; G2 for real demonstrations. |
| M04 | Closure `test_profile_scope_changes_and_superseding_nonpasses_remain_distinct`; structural PG result tested at 25 hours, unchanged authority remains applicable; independent original Session 410 remains S03. | Pure profile table is not end-to-end current schema/build/environment invalidation for combinations not represented in the initial profile. |
| M05 | Closure PG verification head explicitly displays newer failed result before withdrawal; offline checks distinguish unsupported/inconclusive. | Extend actual PG to all newer non-pass variants if needed; none grants permissions. |
| M06 | No actual Agent capability acceptance run. | G2 only: exact bounded criterion and public approved-operation provenance. |
| M07 | PG same Registry selector: old import refused, withdrawal append-only, receipt and audit; PG signed exact prefill tests. | Distinct-criterion independence needs a concrete real-store assertion if not separately witnessed. |
| R01 | Restore actual dump/cache exclusion and historical restore; PG `test_restored_backup_cannot_revive_old_authority`. | Reuse disposable evidence; production restore excluded. |
| R02 | Restore + PG `test_exceptional_recovery_without_restore_retires_populated_runtime_trust`; mode fail-closed `test_missing_mode_holds_draining_and_records_exact_gaps`. | Interactive reactivation/verified Owner recovery stays gated; routine login/logout is not evidence of active recovery. |
| R03 | `test_runtime_trust_inventory`: exact digest, wrong binding/version/oversize holds; protected Operator PG rollback and exact receipt. | Actual private operator/Hello/UAC path with lost reply requires separate approval, not a replay of recovery. |
| R04 | Restore actual post-backup high-water and exact missing UID/digest gaps, no reconstructed history or automatic clearance. | Reuse this scoped evidence. |
| U01 | Desktop typed read-only status and renderer expiry tests; Timing freshness regression prevents old samples regaining freshness. | Actual Owner walkthrough G2; synthetic renderer/native tests do not establish that. |
| U02 | Desktop native exact digest and renderer uncertainty hold/read, PG scoped operation receipt. | No interactive Hello/UAC or actual Agent history walkthrough. |
| A01 | PG Sessions `test_audit_failure_rolls_back_slot_counter_receipt_and_proof_use`, Registry and Operator rollback and Restore no-cache dump. | Independent pruning/retention pressure must assert durable audit/manifest/result identities remain and no pulse audit is emitted; do not claim actual production retention. |
| A02 | Earlier exact-head source review PG/Timing and staged desktop/wire above; Closure affected cases only. | Full final-head combined regression, configured vault, native and qualifying capacity remain separate; skips are not passes. |

**G2/G3 remain closed.** Authorized G1 fakes/PG cannot discharge C03/C04/C05/C08/M06
or actual-host portions of shared rows. G3 production identity/deployment/provisioning,
real credentials and infrastructure changes are not in this matrix.

## Proposal for Codex review and Craig approval — not runnable authority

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
the existing disposable dependency directory as `$d`. Suggested first release
requests **one** command, with no overlap:

```powershell
$py = 'build/dot-pass4-venv/Scripts/python.exe'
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
