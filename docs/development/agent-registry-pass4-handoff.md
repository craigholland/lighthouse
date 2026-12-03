# Pass 4 implementation handoff — gated

**Current Owner amendment, 2026-12-03:** G1 implementation was released and
Codex now owns Issue #75/PR #77. Craig approved
[750 presence issuances/minute globally and per certificate](https://github.com/craigholland/lighthouse/issues/75#issuecomment-7391365791),
superseding the initial 600 profile. All other budgets, workload and trust
rules remain unchanged. The initial design-release instructions below retain
their historical baseline; they do not undo the recorded G1 release. G2/G3 and
any new native run remain separately gated. Keep the existing PR/history and
separate checkouts; Dot need not resume implementation.

Future Implementation Engineer: **Dot**. Lead/independent implementation reviewer:
**Codex**. Architecture, implementation release, operational acceptance and merge:
**Craig**. Target branch: `development`.

**Do not start implementation from this document or the existence of its Issue.**
Craig has approved **all nine decisions**: D1–D5, autonomous Connector and A1/B1/C1.
The [approved decision register](agent-registry-pass4-design.md#1-approved-owner-decisions),
specification v2.5 and client protocol define binding architecture. No D/A/B/C
decision remains unresolved. This is the final prepared engineering handoff.
**Implementation, G1, G2 and G3 remain CLOSED.** Craig's final review and explicit
release of Issue #75 at the final documentation SHA are still required. Document
publication/PR merge is not release. Do not reopen decisions or invent a fallback.

## 1. Objective, references and verified starting point

Implement one provider-independent Runtime Connector boundary with an initial
Codex adapter, protected client recovery, authenticated heartbeat/renewal,
independent presence/context/operational state, immutable capability manifests and
verification evidence, and native Owner status/management.

Read the [investigation](agent-registry-pass4-investigation.md),
[technical design](agent-registry-pass4-design.md),
[Specification v2.5](../architecture/agent-registry-identity.md),
[roadmap](agent-registry-roadmap.md),
[Runtime client contract](agent-registry-runtime-client-contract.md),
[Pass 3 evidence](agent-registry-pass3-verification.md), AGENTS and applicable
Craig Architecture/backend/frontend/development/Docker contracts. The current
Owner Pass 4 assignment does not authorize the independent architecture research.
No archived implementation, Party hierarchy, History/Activity base, event bus,
workflow engine, generic adapter registry or universal capability framework.

Preparation baseline: `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`, PR #74 merge,
tree identical to independently approved `60deb39`; one Alembic head
`20261202_09`. Re-fetch and compare the actual development branch and migration
head before implementation. Stop for conflicting concurrent changes; do not reset,
overwrite or silently rebase another engineer's work.

## 2. Gates and non-goals

| Gate | What it permits | Required release |
| --- | --- | --- |
| G0 — design | Source/docs/help/schema investigation; isolated no-Agent transport/custody probes; design commits/Issue/PR only. | This Owner assignment. Current state. |
| G1 — implementation | After release: bounded source/migrations/tests/UI, fake provider observations, disposable PG/PKI/Caddy/Windows helper tests; no real Agent context/turn or production enrollment. | All nine decisions approved. Craig must still explicitly release Issue #75 at the final documentation SHA after review. Not yet released. |
| G2 — actual Codex integration acceptance | Exact separately selected Runtime/Machine/certificate/key, App Server context, temporary scope and bounded Owner-operated Agent activity. | A concrete packet with versions/IDs, sandbox/repository, requested activity, limits, cleanup and residual state, separately approved by Craig. No inherited permission to log in or invoke a model. |
| G3 — production activation | Production identities/keys/certificates, Connector run, ingress cutover and migrations. | Separate reviewed operational proposal and explicit Craig authorization. |

The separate App Server **context choice** is accepted; no actual binding has
been selected or provisioned. Do not start that context as a consequence of this
handoff. The Owner's Agent host owns reasoning, provider access and approvals.
No Dot/Claude adapter, messages/acknowledgements, WorkAssignment, RoleAssignment,
ProjectRole persistence, routing, automatic selection/handoff, model invocation,
provider login, firewall change, live vault/PKI/data change, autostart or deployment.
Keep Craig's current Windows account/session and separate agent App identities.
The Connector is an autonomous Machine-local background service with its internal
Session manager/heartbeat/observer/journal/diagnostics. It must operate with the
Lighthouse UI closed; its native helper is not another heartbeat service. No Agent
host control. Architecture does not authorize autostart/service installation.
Linux production Connector is deferred beyond Pass 4 and Lighthouse 1.0; preserve
existing Linux backend/wire tests without implementing Linux custody.

## 3. Dependency-ordered implementation

Use `dot/agent-registry-pass4` and **one coherent implementation PR to development**.
The nine internal slices below are commit/checkpoint boundaries, not independent
workers/backlog or nine PRs. Contracts/binding/current-lease persistence precede
client custody; issuance/recovery precedes renewal and assembled observation.
Each slice preserves final integrated ownership by Dot; Codex independently reviews
the actual assembled code. A material reason to split PRs returns for review first.

After explicit G1 release, fetch current development and compare the baseline/head.
If design PR #76 is not yet merged, import/review the exact approved documentation
lineage into Dot's isolated feature branch; do not silently omit earlier design
commits, change a reviewed SHA, overwrite others or merge anything into protected
development/main. Issue #75 identifies the authoritative final documentation SHA.

| Slice and dependency | Concrete bounded implementation | Required checkpoint evidence |
| --- | --- | --- |
| 1 — foundation | Native integration/presence/intent/observation/capability values and errors; consuming Protocols/models; immutable Owner integration binding; append-only Alembic chain with current-lease/verifier projection foundation and explicit wiring. | Pure domain/import ownership, binding uniqueness/Owner audit, populated migration preserves UUIDs/original receipts and never extends authority; shared current-lease reader identified for every consumer. |
| 2 — protected client; depends 1 | Windows CNG/Schannel/DPAPI/helper profile, exclusive atomic journal and real Pass 3 enroll/create/inspect/recovery/replacement sequencing through injected signer/transport. | Native non-exportability/TLS/ACL/atomic-write/corruption/competing-process tests and uncertain-commit recovery. No current production credentials or Agent context. |
| 3 — A1/admission; depends 1–2 contracts | Strict presence DTOs and exact fingerprint/UUIDv5 rules, proof cache/descriptor/counters/windows, idempotent issuance and signed recovery; extend exact Runtime routes/signature lists/candidate Caddy only. | Actual PG duplicate/conflict/rollback/restart/status/410/exhaustion and delayed-original races; one nonce/charge, all approved limits unchanged, no lease renewal. No permanent pulse log. |
| 4 — lease/connection; depends 3 | Signed heartbeat transaction, current sequence/receipt/lease updates, all Session creation/replacement/inspection/metadata/lifecycle readers and invalidation; independent original receipts and >24-hour verifier lifetime. | Actual PG lock-wait/expiry/lifecycle/replacement/migration races and lost responses; no revival or extra fence; original 24-hour recovery cutoff still enforced. |
| 5 — autonomous Codex Connector; depends 2–4 | Outer background entry point, independent heartbeat/observer loops, exact local metadata adapter, version/schema pinning, B1 generations, own-helper/observer shutdown and journal recovery. | Fake/disposable provider loss/hang/IPC cancellation and UI-independent scheduling; old observer samples discarded, initial Codex actual generation null. G2 actual context/turn still separately gated. |
| 6 — states/mode; depends 4–5 | Five-dimensional values/projections, separate sample freshness, meaningful bounded observation history, Owner Normal/Draining CAS/audit and typed native API/view integration. | Available+Awaiting input, Busy without WorkAssignment, unsupported pause, independent freshness, mode persistence/authority/rollback; no role mutation or host control. |
| 7 — capabilities; depends 1/5/6 | Explicit Agent/integration claims, immutable manifest aggregate/revisions and result/acceptance/withdrawal records; fixed four-profile rules, bounded source proposals/reports and Owner fresh-body publication/acceptance use cases. | Real PG immutable grants/current-head races/audit rollback; exact source/method/evidence, later-failure suppression, unknown generation Inconclusive, no age-only expiry or permissions. |
| 8 — UI/recovery; depends 6–7 | Assemble native Registry status/forms/history and operation-receipt UX; public inventory v2, backend/private-operator/digest receipt and mode/capability high-water/gap reconciliation; cache-data backup exclusion and runbook changes. | Real historical restore and no-restore exceptional recovery, first-request/restart denial, old trust retired, no restored green/mode clearance; nonce absent from application export/dump data, existing data/history retained. Native UI fakes then approved G2 walkthrough. |
| 9 — integrated acceptance; depends all | Exact-head backend/native/frontend/PG/TLS/Caddy regression, approved 100/shared-certificate healthy/recovery/legacy-load matrix and C1 starvation control; final contracts/evidence/cleanup. | Complete matrix below with actual versions/commands/counts/skips, no fake substituted for real platform/PG/approved Agent proof. G2 actual Codex only with exact Craig packet; G3 untouched. Codex source review, Craig final acceptance/merge. |

### Concrete domain, persistence and contract ownership

The [design ownership table](agent-registry-pass4-design.md#2-components-and-ownership)
sets paths. Native integration binding, Session-current-presence/intent/receipt,
five-state/provenance and capability/revision/result values and errors remain
framework-free. Input/output models are frozen, strict and bounded in
`services/models/`; explicit maps cross domain boundaries. No Pydantic/OS/SQL types
in domain, and no provider SDK/OS reference objects in application Protocols.

Reuse existing `TransactionManager`, Registry/Owner admission, signer/transport
semantics and explicitly injected repository scope. Focused consuming contracts
cover Runtime client/signing/Machine TLS, journal, provider observation, presence
store and capability store. Document timeouts/cancellation/uncertain outcomes;
do not add a generic UoW, adapter registry or evidence engine.

| Persistent owner | Required identity/state/integrity |
| --- | --- |
| Existing Runtime | ParticipationMode Normal/Draining, monotonic version and attributable last Owner operation/time. No heartbeat write permission to mode; initial migration alone defaults old rows Normal. |
| `runtime_integrations` | Independent UUIDv4 binding revision; exact Agent/Runtime, adapter/schema/config/environment/context; one open per Runtime and unique open adapter/environment/context. Owner rebind closes old authority/fence atomically. |
| Existing original `runtime_sessions` | Preserve immutable creation/replacement receipt and active-slot uniqueness; no direct lease mutation. Nullable operation integration binding preserves legacy unbound conformance without implicit adoption. |
| `runtime_session_presence` | Independent UUIDv4, unique exact Session FK, same-secret hash/current lease, accepted sequence/receipt, pending/latest-closed metadata, monotonic watermarks/current recovery identity. Metadata contains no raw nonce; exact Runtime/integration/epoch constraints, no second active-Session authority. |
| `runtime_presence_challenges` | Independent UUIDv4, exact Session/parent/purpose/recovery and immutable issued/deadline/nonce hash; bounded live public nonce, terminal consume/invalidate transitions. Unique normal identity `(Session,intent_number)` and recovery identity `(Session,intent_number,recovery_number)` with separate finite-purpose constraints; one live child predecessor. Partial/null constraints must enforce these actual cases, not rely on NULL-distinct behavior accidentally. Raw nonce redacted at terminal state. |
| `runtime_presence_admission` | Independent UUIDv4, unique global/certificate scopes; bounded exact rolling issuance windows and post-lock time under Registry serialization. No row per pulse or unknown claimed Runtime quota. |
| `runtime_observations` | Independent UUIDv4, exact Session/binding/source/generations/sample; monotonic per-dimension sample tracking, bounded meaningful changes, 256/Runtime and seven-day pruning only. |
| `capability_manifests` / `_revisions` | Independent UUIDv4 aggregates/revisions with exact subject/FKs, current pointer/high-water/epoch, immutable content/ordinal/digest/Owner operation. Separate natural uniqueness/current-head CAS. |
| `capability_verifications` | Independent UUIDv4 immutable accepted-result or acceptance-withdrawal records, exact criterion/subject/revision/scope/evidence and producer/verifier/Owner; withdrawal links real prior result without fabricated test outcome. |

Append revisions after actual `20261202_09` (recheck for drift), never edit deployed
migrations. Upgrade both fresh and populated databases; retain business UUIDs,
associations/token references, receipt history and current revocations. Backfill
presence only from still-available original expiry/verifier, with no lease extension
or inferred credential. New runtime grants are narrowly scoped; only bounded
operational caches/history can be pruned, never audit/manifests/verification/trust
history. All repositories share the injected SQLAlchemy Session and never commit.
Final state/audit share one transaction; external/native/provider I/O stays outside.

The [client protocol](agent-registry-runtime-client-contract.md#71-strict-typed-presence-issuance-input)
is the field/fingerprint/response/echo reference. Existing Host/Origin/CSRF/native
confirmation/fresh exact-body grants/no-store/finite errors and operation-receipt
reconciliation remain for Owner writes. Native changes add only typed finite actions,
never generic shell/path/API access. UI separates Connection/Health/Availability/
Operation/Mode, current versus historical receipts and declared/observed/verified/
Inconclusive/stale/withdrawn capabilities; no work buttons or routing.

### Required implementation details

- Keep the original Session receipt immutable. Add one current presence/lease owner,
  not a second active-Session table. Persist the same execution secret's hash with
  Session lifetime without extending creation-operation receipt retention. Migrate
  existing rows without extending authority. Update **every** Session eligibility,
  replacement and metadata consumer; do not patch only heartbeat/UI code.
- A configured Pass 4 binding must be part of the signed Session proposal/final
  comparison. Preserve legacy unbound Pass 3 conformance without silently attaching
  an old Session to a new integration. Integration rebind invalidates prior authority.
- Heartbeat stays 15 seconds, lease 60, four misses diagnostic, no Busy ceiling.
  Use the exact request/challenge/receipt tuples and final lock/time sequence in
  design §6. D2 approves separate presence issuance/recovery and
  signed attempts from legacy admission: 750 issue/1,200 attempts per
  certificate and global per rolling minute, 400 presence slots plus reserved 256
  legacy, and four outstanding per Runtime/certificate combined. Preserve legacy
  30/120 issuance and 60/240 attempts, exact route/purpose classification and
  restart semantics. Durable bounded presence windows/cache; no permanent pulse
  operation/audit. Record real 100-concurrent/shared-certificate capacity rather
  than treating arithmetic as load evidence. No fixed-minute or automatic-limit fallback. C1 starvation testing must explicitly
  show/document possible sibling expiry while keeping the healthy-load case separate.
- One journaled heartbeat in flight; uncertain submission uses signed result
  recovery. A verified serialized nonacceptance closes its old proofs. Ordinary
  challenge issuance cannot invalidate another live intent. Lost-response recovery,
  duplicate/replayed proof and current inspection never renew.
- Unknown or unavailable provider context must not stop an otherwise eligible
  Connector from reporting its own health. No query/approval reply may load,
  resume, start, interrupt or operate an Agent. Preserve observed close-EOF behavior
  with bounded own-channel disposal; never kill the independently operated host.
- Use Owner grants/audit for binding, manifest, evidence and draining changes.
  Reconcile uncertain writes by public operation identity. Put new Protocols in
  contracts, validated inputs in models and native reusable values/errors in domain.
- Follow the **approved D3 amendment preserved in specification v2.5**: use OperationalState
  Idle/Busy/Awaiting input/Paused/Unknown and independent Owner-only ParticipationMode
  Normal/Draining. Busy is observed execution, not a persisted WorkAssignment.
  Mode survives Idle, restart, Session replacement, migration/rebind and lifecycle transitions;
  no external Agent control or role-occupancy change. No heartbeat can set/clear it.
- Capability publication and verification follow **approved D4/D5**.
  Explicit integration/Agent kind; producer, verifier and attesting Owner remain
  different facts. At most eight proposed claims/technical reports per observation,
  within 4 KiB, are unpublished bounded data, not an upload queue. Owner publication
  and typed report acceptance use fresh grants; no Agent/adapter self-publication
  or self-attestation. Adopted revision is not verification or permission.
- D5 replaces universal 24-hour **verification** expiry with its named
  structural/conformance/environment/demonstration profile rules; keep the Pass 3
  24-hour operation-result cutoff. Current applicability checks exact relevant
  factors/latest criterion result, not a convenient old pass. Per-dimension 30-second
  sample freshness is separate; healthy Connector samples do not refresh stale
  context/execution. No timed verification policy or Runtime-selected TTL by inference.
- The Windows native helper is an outer profile; pin source/runtime/IPC and verify
  packaging without an SDK requirement. No .NET, CNG, DPAPI, D-Bus or OS-specific
  reference in the consuming contracts. Do not implement Linux production custody
  in Pass 4 or make it a 1.0 requirement; plaintext 0600 is not equivalent custody.
- Under approved A1, journal intent/issuance fingerprint before the challenge POST;
  exact duplicate issuance replays the original descriptor/status without new
  budget/nonce/slots, including concurrency/restart. Terminal detail ages out only
  to explicit older 410 under closed-number watermark. Keep a bounded public-nonce
  cache (not a secret store); redact terminal nonce. Presence-only transient UUIDv5
  correlation does not change entity/Pass 3 operation UUIDv4 rules. New recovery
  proof identity cannot replace a live proof, close a parent unsigned or renew.
- Under approved B1, availability is only Available/Unavailable/Unknown; accessible
  approval wait is Available + Awaiting input. Distinguish observer-generation UUID
  from actual context-generation evidence; initial Codex uses null/unknown for the
  latter, not thread/tree IDs or reconnect aliases. Discard old observer queues and
  take a fresh snapshot; no implication of context replacement. D5 required unknown
  factors remain Inconclusive, without hiding fresh Busy/Idle observations.
- Under approved C1, no per-Runtime fair-share quota/scheduler. Demonstrate safe
  bounded shared-certificate saturation and honest possible sibling expiry. A
  pre-crypto claimed Runtime UID is not trustworthy quota identity; post-signature
  filtering alone cannot protect earlier shared issuance/crypto allowance.
- Upgrade public recovery inventory/version handling and private operator together.
  Missing/old/incomplete capture stays closed. Preserve post-backup high-water/gaps;
  never invent lost content or silently reconfirm restored manifests/evidence.
- Base health-only deployment, native Owner listener and private operational
  configuration remain unchanged unless a separate G3 proposal is approved.

## 4. Acceptance matrix

G1 rows require implementation release; G2 rows additionally require the concrete
actual-Agent approval. Fakes are appropriate where indicated and never substitute
for the real surfaces named in the evidence column. Run both positive and negative
controls so a disconnected fixture cannot masquerade as certificate/proof denial.

| ID | Scenario | Required observation/evidence | Gate |
| --- | --- | --- | --- |
| C01 | Exact Runtime/Agent/Machine/context binding; two Runtimes of one Agent | Different selected contexts/journals/keys; swapped, ambiguous, wrong-environment or duplicate current context binding denied; never choose first stored thread. | G1 + G2 exact real context |
| C02 | Connector startup/shutdown/disconnection | Independent loops, bounded helper exit/IPC cleanup, journal reconciled; host remains running; no automatic mutation/host restart. | G1, repeat G2 |
| C07 | Autonomous Connector and closed desktop | UI closure does not stop Session/heartbeat; hung observer cannot block renewal. Connector stop/failure eventually expires lease; no Agent-host stop/restart or separate heartbeat service. | G1 disposable, G2 actual bounded walkthrough |
| C08 | Simultaneous Owner TUI and Connector on selected App Server/context | Both connected concurrently; Craig can interact normally within the approved G2 packet while Connector observes availability/operation independently. TUI retains approval requests; Connector neither intercepts/answers/interferes nor submits turns/invokes models/controls execution. Connector disconnect/reconnect leaves TUI session undisrupted; Connector shutdown terminates neither TUI nor App Server. Sequential disposable-client evidence is insufficient. | G2 only; separate explicit Craig approval, not authorized now |
| C03 | Healthy Connector, available context | Actual exact loaded context is observed and provenance/freshness displayed; a stored unloaded thread is unavailable. | G2 |
| C04 | Healthy Connector, context unavailable/stopped | Explicit Owner stop/unload of the selected test host/context; heartbeat remains accepted while context becomes unavailable/unknown. EOF is not claimed as a physical-exit witness. | G2 |
| C05 | Waiting for human approval/input | Actual exact-context pending flags: availability Available, operation Awaiting input. Connector does not answer; Owner host handles it. Unsupported goal-paused never becomes execution pause. | G2 |
| C06 | Hung reads, unsupported version/schema, malformed payload, unrelated context | Finite timeout/Unknown; unrelated events ignored; no raw content retained; heartbeat independent; no fallback socket/host/provider. | G1; G2 controlled host loss |
| S01 | Initial authentication and Session | Existing enrollment, exact-key/cert/fence, original receipt and one active slot; wrong tuple/secret/transport rejected. | G1 actual PG/TLS/Windows |
| S02 | Heartbeat and renewal | Signed exact tuple/nonce/sequence; last accepted time and +60-second current lease; immutable original receipt/fence unchanged. | G1 actual PG/TLS |
| S03 | Busy 45 minutes/hours; receipt retention passes 24 hours | No Busy timer; actual PG historical fixture with expired creation receipt but eligible renewed Session; inspection/heartbeat still work with Session hash; operation recovery cutoff still 410. Also a bounded real busy Agent interval. | G1, G2 real interval |
| S04 | Four missed pulses, interruption, expiry and post-expiry heartbeat | Diagnostic threshold does not add grace; fresh DB time determines expiry; late pulse/recovery/inspection cannot revive it. | G1 |
| S05 | Expiry/certificate/nonce/Owner deadline during lock wait | Independent real PG connections hold relevant locks; final fresh clock denies after wait, without partial renewal/state/audit. | G1 actual PG |
| S06 | Revoked originating key, revoked certificate on established TLS, suspended parent/Runtime/Machine, closed association | Current authority rechecked for every pulse/recovery/inspection; an alternate leaf/key never substitutes for the original binding. | G1 actual PG/TLS |
| S07 | Concurrent heartbeats, duplicate intent, nonce replay and mismatched sample/sequence | At most one next sequence; no double extension; issuance alone has no authority/invalidating effect; dedicated durable issuance bounds survive restart; attempt deques retain documented reset semantics. | G1 actual PG |
| S08 | Heartbeat vs replacement, key rotation and Machine migration | Either serialization winner has the prescribed result; old fence never renews after activation; legitimate prior renewal does not silently rebase/cancel the exact replacement. | G1 actual PG |
| S09 | Heartbeat vs lifecycle suspension/retirement/reactivation | No stale renewal after cascade; history retained; reactivation never resumes the old Session. | G1 actual PG |
| S10 | Lost heartbeat response after commit; before commit; delayed old request | Fresh signed recovery returns original receipt without renewal, or establishes nonacceptance and invalidates old proofs; delayed mutation then fails. Superseded history is reported honestly. | G1 actual PG/wire faults |
| S11 | Connector crash/restart and Machine sleep | Original execution/operation survives protected journal; confirmed Session uses current inspection; uncertain creation/replacement uses original recovery; no competing Session/takeover. Expired or missing material holds. | G1 native/PG; G2 controlled restart |
| S12 | Native transport and proxy boundary | Real non-exportable CNG + Schannel Machine TLS through candidate Caddy, strict fixed origin/name/root; missing/wrong leaf, headers/framing/routes and unpinned upstream denied. Backend/DB not LAN-published. | G1 disposable Windows/Linux |
| S13 | Approved capacity and traffic isolation | Real PG/HTTP/signing/transport at 1/5/10/25/50/100 synthetic Runtimes, separate and all-shared certificates, synchronized/phased starts, 50% extra recovery and concurrent legacy requests. Proposed p99 issue-to-commit <5s; 15-minute healthy run at 100, bounded smoke/boundary runs at smaller cells, no unintended expiry. Capture latency, lock waits, row/window/cache bounds, cleanup and legacy progress under unchanged 30/120, 60/240 controls. No actual Agent work or new soak framework. | G1 after final release |
| S14 | Saturation, malformed purpose, attempted class escape, restart and clock regression | Presence cannot use/increase reserved legacy allowance or route a legacy request into presence budget; combined per-pair bound remains four. 656 total open bound under approved profile, bounded attempt queues/failure audit, no nonce replay after pruning/restart. C1 saturation can expire siblings; no fairness claim or new quota. Denial never adds grace. | G1 after explicit Issue release |
| S15 | Issuance response lost before/after commit, concurrent duplicates/restart | A1 same stable identity/fingerprint returns one original valid descriptor, nonce/deadline, one issuance/slot charge. Rollback no charge; exact retries work at full budget/cache; conflicts reject without replacement. No lease/fence/heartbeat sequence change from issuance. | G1 after explicit Issue release |
| S16 | Consumed/expired/closed/pruned challenge, counter exhaustion and recovery issuance uncertainty | Exact retained status, no silently new proof; old detail 410/high-water denial, stale number/UID or global UUIDv4-validator bypass denied. Recovery-child exact retries idempotent; new child cannot replace live proof. All three counters monotonic/exhaustion fail closed; bounded raw nonce/cache metadata, terminal nonce redacted; no raw nonce in application/trust exports or logical dump data. | G1 after explicit Issue release |
| S17 | Delayed original issuance/submission versus signed recovery | Original commit wins -> exact result; recovery wins -> durable nonacceptance and old-proof denial, even if original issuance never committed. No unsigned closure/new mutation while uncertain, and no renewal from issuance/recovery. Journal interruption preserves same identities. | G1 after explicit Issue release |
| J01 | Journal plaintext/ACL/reparse/corruption/tampering/competing process | No secret on disk/logs/arguments; wrong scope/binding/epoch and malformed data fail closed; independent process lock and interrupted atomic replacement tested. No credential/key export. | G1 native Windows |
| J02 | Helper stalls or transport timeout | Bounded own-process cleanup; cancellation means uncertain, not rolled back; Agent host not killed; lifecycle resume never fabricates current authority. | G1, G2 host independence |
| P01 | Platform boundary and packaged helper | Same neutral client intent/conformance contract works with Windows profile and existing Linux disposable software-key/verified-TLS fixture; no Windows types/dependencies in backend/core. Pin helper source/IPC/PowerShell runtime and fail mismatch/missing APIs without download/SDK install/fallback. Linux fixture is protocol evidence only; production Connector/custody is deferred beyond Pass 4/1.0. | G1 |
| O01 | Idle, Busy, Awaiting input | Recognized source and fresh samples; valid skipped transitions tolerated; no task-progress or WorkAssignment record inferred. | G1 model, G2 actual provider |
| O02 | Paused | Generic authenticated contract accepts only explicitly supported evidence; Codex goal-paused/stalled status does not masquerade as execution pause. Initial real-adapter limitation displayed. | G1; honest G2 unsupported result |
| O03 | Draining and Owner clearance | All mode/operation combinations valid; Runtime cannot set/clear mode; explicit fresh Owner CAS/audit, rollback/uncertain result handled. Idle/rebind/restart/new Session/suspension/reactivation cannot clear Draining. Underlying operation remains visible; no role mutation or external work-control claim. | G1 native/API |
| O04 | Invalid, repeated, old, unknown and stale observations | No false freshness from cached per-dimension sample; newly healthy Connector cannot refresh stale context/execution. 30-second proposal independent of lease; connection can remain valid while samples stale. | G1 |
| O05 | Busy/specification and UI semantics | v2.5 preserves approved amendment; Busy never creates/updates WorkAssignment, participation, permissions or role occupancy. Five separate dimensions identify report/source versus Owner request and enforcement limits. | G1 |
| O06 | Observer reconnect versus actual context generation | New observer UUID does not fabricate incarnation or stale unrelated profiles; fresh read after loss, old notifications discarded. Current Codex wire requires null/Unknown and no undeclared evidence object; dependent applicability Inconclusive while fresh Available/Busy remains observable. Native known-factor fixtures test invalidation without inventing Codex wire support. | G1, G2 honest public-interface limit; B1 accepted limit |
| M01 | Agent and Runtime declarations, schema bounds/unknown fields/duplicates | Correct subject, explicit integration/Agent kind, actual declaration/implementation/publishing sources, bounded eight-entry unpublished proposals/technical reports within 4 KiB; no self-publication. Independent format/wire version; no messaging or privilege. | G1 |
| M02 | Immutable revisions and competing Owner publications | UUID/ordinal/current-head CAS and exact FKs; one winner; rejected SQL history mutation; all original revisions retained. | G1 actual PG |
| M03 | Capability/result/attestation provenance | Exact revision/kind/subject/criterion/source/binding/evidence digest; distinguish producer, verifier and accepting Owner with tested/recorded times and fresh audit. Adapter conformance pass cannot become Agent demonstration or claim Owner identity. | G1 |
| M04 | Every D5 invalidation-matrix row and initial age rule | Relevant manifest/adapter/schema/config/context/key/cert/association/epoch changes invalidate applicable result; irrelevant key change need not expire pure structure. Stable structural test remains applicable after 24 hours; original Session cutoff stays. Unknown required factors inconclusive; heartbeat/read/Owner reconfirmation cannot rerun or refresh a test. | G1 |
| M05 | Later verification failure/unsupported/inconclusive result | Declaration/history retained; older pass cannot remain green; capabilities never grant Project permissions or change roles. | G1 |
| M06 | Actual Agent capability acceptance | Real context-observation evidence identifies exact context/source as integration evidence. Any Agent-demonstration claim needs actual separately approved operation, criterion and public result; no implication of universal competence or access. | G2 |
| M07 | Latest failure, attestation withdrawal and imported old report | Current failed/unsupported/inconclusive/invalidated result suppresses old green; older imported pass cannot clear it or a different criterion's failure. Source-prefill cannot spoof authenticated acceptance. History remains; no generic runner or remote evidence fetch. | G1 |
| R01 | Actual PG dump excluding ephemeral proof-cache data, valid presence/evidence, later revocations/manifest changes, historical restore | Current protected v2 inventory retained; synthetic raw-nonce canary absent from dump/restore cache; obsolete Sessions/proofs denied on first request, fresh app/pool start and completed recovery; no current green status from restored observations/evidence. | G1 actual PG |
| R02 | Exceptional Owner recovery without restore | Same populated trust retirement/stale applicability as R01; protected mode summary retains Draining across restore/reactivation or restricts participation on unknown mode. Routine login/logout/fresh verification leave epoch/trust/mode unchanged. | G1 actual PG |
| R03 | Missing/old/oversized/mismatched inventory; failure or lost recovery receipt | No truncation/guess; held closed; exact digest and version checked across private operator/backend; reconcile committed receipt without repeating recovery. | G1; private Hello/UAC still separately gated |
| R04 | Post-backup missing revision/evidence identities | Current bounded v2 summaries preserve known revision high-water/latest result UID-digest gaps; historical content retained where available, no invented lost facts. Owner reconfirmation/new result required; no automatic old pass/mode promotion. | G1 actual PG |
| U01 | Native Owner administration and independent state labels | Connection, Connector health, context, operation/source, last accepted heartbeat/current lease and stale/unknown are distinct; cached green state expires conservatively. | G1 native/UI; G2 actual walkthrough |
| U02 | Manifest/evidence/adoption/history UI and lost write response | Exact target/digest confirmation; current vs adopted revision and stale evidence visible; public operation receipt instead of automatic Save replay. No secret/private evidence leak. | G1 native/UI |
| A01 | Audit/SQL/transaction/retention failures | Consequential state + audit atomic; failure rollback; bounded separate denial audit; no pulse audit; operational pruning cannot delete security/manifest/evidence history or alter authority. | G1 actual PG |
| A02 | Full regression and evidence limits | Existing domain/Owner/Project/Repo Account/GitHub/Registry, native, frontend, actual PG/TLS/Caddy and configured real-vault tests; exact head/versions/counts/skips/cleanup. Carry prior unexecuted acceptance explicitly. | G1, approved G2 |

## 5. Verification and delivery

Use the [current verification contract](__ai__.md#verification-contract), existing
Python 3.15+ unittest fixtures and actual PostgreSQL 17. No package manager, CI,
generic UoW, alternative store or new backend worker. SQL DDL is Alembic only.

**Restart admission guarantees:** PostgreSQL rolling issuance accounting survives
backend restart; signed-attempt admission is a bounded in-memory deque and resets
on restart, consistent with Pass 3. Do not claim its 1,200 presence or legacy
60/240 attempt window spans restarts. Durable proof/intent consumption, Session
fencing/sequence and current authority still prevent replay/renewal by restart.
Exercise both reset and persistence in the disposable restart cases; do not clear
SQL issuance rows or add a rate-limiting service. C08 remains a separate G2 test,
including Owner TUI interaction and approvals; do not run it under this design gate.

```powershell
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -v
# From src/frontend:
npm test -- --run
npm run build
# From src/frontend/src-tauri:
cargo fmt --check
cargo test --locked --offline --all-targets --features owner-operator,tauri/custom-protocol
# From repository root:
.\.venv\Scripts\python.exe -m unittest tests.caddy.deployment_checks -v
git diff --check
```

Load only disposable fixture configuration through private files, never real
protected credentials. Also run the maintained actual Caddy proxy and Runtime
wire harnesses with explicit synthetic PKI, current source/image and cleanup.
Extend them rather than claiming separate signing/TLS units establish the assembled
path. Record native Windows separately from actual Linux. Skip counts are limits,
not passing evidence. No tests/commands run a production migration or G2 operation
merely because the suite is invoked.

Deliver exact final SHA and PR, concise architectural summary, concrete per-case
matrix results and limitations, migration/grant/retention changes, updated local
contracts and client contract, actual commands/versions/failures/cleanup, and any
unresolved blocker. Preserve failed evidence; diagnose a real source issue before
retrying. Do not substitute fakes for real PG, native custody or approved actual
context acceptance. Codex independently reads the implementation and periphery.

Stop and report on an unsupported transport/custody/schema, a required behavior
that would invoke/control an Agent, weakening of old authentication/history,
unbounded pulse retention, missing restoration evidence, needed production action
or an evidenced material contradiction with the approved architecture. Bring the
actual code/interface evidence and a concrete proposal to Codex/Craig; do not grant
yourself a fallback or advance to Pass 5/Communication Core. Ordinary implementation
choices belong to Dot within these contracts; do not turn routine fixes into new
architecture approval questions or reopen A1/B1/C1.

After acceptance and Craig's merge, stop. No production activation is implicit.
