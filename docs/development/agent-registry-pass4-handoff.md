# Pass 4 implementation handoff — gated

Future Implementation Engineer: **Dot**. Lead/independent implementation reviewer:
**Codex**. Architecture, implementation release, operational acceptance and merge:
**Craig**. Target branch: `development`.

**Do not start implementation from this document or the existence of its Issue.**
Craig has approved [D1–D5 and the autonomous Connector](agent-registry-pass4-design.md#1-decisions-for-craig),
recorded in specification v2.4. **Implementation, G1, G2 and G3 remain CLOSED.**
The final handoff needs explicit resolution of A1/B1/C1 below and Craig's release
of Issue #75 at the final documentation SHA. Design approval, document publication
or PR merge is not that release. Do not reopen the approved D decisions or let Dot
invent a fallback for pending A–C choices.

| Pending blocker | Recommended resolution for Craig | If not accepted |
| --- | --- | --- |
| A1 — issuance replay | Presence-only stable transient UUIDv5/counter identity, canonical typed fingerprint, short-lived public-nonce replay cache and bounded terminal detail/older 410; no extra issue credit/slot for exact retry | Revisit identity/retention explicitly; no fresh-nonce retry, permanent pulse log or global weakening of UUIDv4 operation IDs. |
| B1 — Codex context generation | Report unknown actual incarnation when the public interface cannot prove it; distinct observer ID, useful current state, Inconclusive context-dependent verification | Positive incarnation requires separately approved reliable witness/interface, not fabricated UUIDs or a D5 waiver. |
| C1 — fairness | Accept certificate/installation shared admission failure domain for 1.0; no new Runtime quota/scheduler | Return for approved authenticated-issuance/allocation/isolation design; no claimed-UID quota or budget increase. |

## 1. Objective, references and verified starting point

Implement one provider-independent Runtime Connector boundary with an initial
Codex adapter, protected client recovery, authenticated heartbeat/renewal,
independent presence/context/operational state, immutable capability manifests and
verification evidence, and native Owner status/management.

Read the [investigation](agent-registry-pass4-investigation.md),
[technical design](agent-registry-pass4-design.md),
[Specification v2.4](../architecture/agent-registry-identity.md),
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
| G1 — implementation | After release: bounded source/migrations/tests/UI, fake provider observations, disposable PG/PKI/Caddy/Windows helper tests; no real Agent context/turn or production enrollment. | D1–D5 approved; A1/B1/C1 resolved and Craig explicitly releases the Issue at final documentation SHA. Not yet released. |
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

Prefer one branch `dot/agent-registry-pass4` and one coherent implementation PR.
Use the five slices below as internal commit/checkpoint boundaries. Explain a
material need for multiple PRs before starting them; do not create an implementation
backlog of independent workers. Dot owns integration, not merely individual tests.

| Slice | Concrete work and affected families | Evidence before building onward |
| --- | --- | --- |
| 1 — contracts, binding and custody | Platform-neutral native values, frozen service models and consuming signer/transport/journal/observation Protocols; outer composition selects provider independently of OS. Immutable binding; first Windows helper/journal profile under `infrastructure/adapters/windows/`. | No OS/provider objects inward; exact-key/leaf selection, pinned helper/runtime/IPC, DPAPI/ACL/atomic journal/lock/corruption tests; no key export/plaintext; original Pass 3 lifecycle reproduced. G1 uses synthetic identities. Linux Connector custody is not this slice. |
| 2 — Codex observation | `infrastructure/adapters/codex/`; explicit local control-socket attachment using native framing; metadata-only exact context; independent observer/heartbeat tasks and finite diagnostics. | Installed help/schema pin, empty-host native transport, loss/timeout/unsupported-schema tests. Actual loaded/busy/waiting context is G2, not a fake pass. No host-control RPC or TCP fallback. |
| 3 — current lease and presence | Append Alembic revision(s) after actual head; presence/cache/dedicated admission/history and Runtime ParticipationMode/version. Extend all current-lease readers, Runtime routes/signatures/candidate Caddy, native mode authority and lifecycle invalidation. | Real PG sequence/expiry/lock/replacement/migration races, nonrenewing recovery and approved capacity/overload matrix. Separate mode/observation authority. Original receipt/cutoff retained; >24-hour Session works. Existing Windows/Linux wire remains. |
| 4 — capabilities and recovery | Explicit integration/Agent claims, immutable manifests and scoped verification/result/Owner-attestation facts; bounded reported proposals/technical observations and source-prefilled Owner forms. Versioned method/invalidation rules; public inventory v2 including mode, capability heads/high-water and known result gaps. | Competing publication, attributable atomic audit, immutable SQL grants, criterion/failure/change applicability, real historical restore/no-restore recovery. No restored green presence/evidence or silent clearing of Draining on first request. |
| 5 — native UI, assembled acceptance and delivery | Existing Registry views/typed API/native broker, independent status/freshness displays, known operation receipt UX, all applicable local contracts and evidence. | Full exact-head regression; approved G2 actual intended-context evidence or an explicit incomplete milestone, with G3 untouched. Codex reviews source and results independently. Craig accepts/merges. |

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
  signed attempts from legacy admission: 600 issue/1,200 attempts per
  certificate and global per rolling minute, 400 presence slots plus reserved 256
  legacy, and four outstanding per Runtime/certificate combined. Preserve legacy
  30/120 issuance and 60/240 attempts, exact route/purpose classification and
  restart semantics. Durable bounded presence windows/cache; no permanent pulse
  operation/audit. Record real 100-concurrent/shared-certificate capacity rather
  than treating arithmetic as load evidence. No fixed-minute or automatic-limit fallback.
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
- Follow the **approved D3 amendment in specification v2.4**: use OperationalState
  Idle/Busy/Awaiting input/Paused/Unknown and independent Owner-only ParticipationMode
  Normal/Draining. Busy is observed execution, not a persisted WorkAssignment.
  Mode survives Idle, restart, Session replacement, rebind and lifecycle transitions;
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
- After A1 approval, journal intent/issuance fingerprint before the challenge POST;
  exact duplicate issuance replays the original descriptor/status without new
  budget/nonce/slots, including concurrency/restart. Terminal detail ages out only
  to explicit older 410 under closed-number watermark. Keep a bounded public-nonce
  cache (not a secret store); redact terminal nonce. Presence-only transient UUIDv5
  correlation does not change entity/Pass 3 operation UUIDv4 rules. New recovery
  proof identity cannot replace a live proof, close a parent unsigned or renew.
- After B1 approval, availability is only Available/Unavailable/Unknown; accessible
  approval wait is Available + Awaiting input. Distinguish observer-generation UUID
  from actual context-generation evidence; initial Codex uses null/unknown for the
  latter, not thread/tree IDs or reconnect aliases. Discard old observer queues and
  take a fresh snapshot; no implication of context replacement. D5 required unknown
  factors remain Inconclusive, without hiding fresh Busy/Idle observations.
- After C1 approval, no per-Runtime fair-share quota/scheduler. Demonstrate safe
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
| S14 | Saturation, malformed purpose, attempted class escape, restart and clock regression | Presence cannot use/increase reserved legacy allowance or route a legacy request into presence budget; combined per-pair bound remains four. 656 total open bound under approved profile, bounded attempt queues/failure audit, no nonce replay after pruning/restart. C1 saturation can expire siblings; no fairness claim or new quota. Denial never adds grace. | G1 actual PG/wire, C1 resolved |
| S15 | Issuance response lost before/after commit, concurrent duplicates/restart | A1 same stable identity/fingerprint returns one original valid descriptor, nonce/deadline, one issuance/slot charge. Rollback no charge; exact retries work at full budget/cache; conflicts reject without replacement. No lease/fence/heartbeat sequence change from issuance. | G1 actual PG/wire, A1 resolved |
| S16 | Consumed/expired/closed/pruned challenge and recovery issuance uncertainty | Exact retained status, no silently new proof; old detail 410/high-water denial, stale number/UID or global UUIDv4-validator bypass denied. Recovery-child exact retries idempotent; new child cannot replace live proof. Bounded raw public-nonce/cache metadata; terminal nonce redacted. | G1 actual PG, A1 resolved |
| S17 | Delayed original issuance/submission versus signed recovery | Original commit wins -> exact result; recovery wins -> durable nonacceptance and old-proof denial, even if original issuance never committed. No unsigned closure/new mutation while uncertain, and no renewal from issuance/recovery. Journal interruption preserves same identities. | G1 actual PG/wire, A1 resolved |
| J01 | Journal plaintext/ACL/reparse/corruption/tampering/competing process | No secret on disk/logs/arguments; wrong scope/binding/epoch and malformed data fail closed; independent process lock and interrupted atomic replacement tested. No credential/key export. | G1 native Windows |
| J02 | Helper stalls or transport timeout | Bounded own-process cleanup; cancellation means uncertain, not rolled back; Agent host not killed; lifecycle resume never fabricates current authority. | G1, G2 host independence |
| P01 | Platform boundary and packaged helper | Same neutral client intent/conformance contract works with Windows profile and existing Linux disposable wire fixture; no Windows types/dependencies in backend/core. Pin helper source/IPC/PowerShell runtime and fail mismatch/missing APIs without download/SDK install/fallback. Linux production custody remains explicitly unverified. | G1 |
| O01 | Idle, Busy, Awaiting input | Recognized source and fresh samples; valid skipped transitions tolerated; no task-progress or WorkAssignment record inferred. | G1 model, G2 actual provider |
| O02 | Paused | Generic authenticated contract accepts only explicitly supported evidence; Codex goal-paused/stalled status does not masquerade as execution pause. Initial real-adapter limitation displayed. | G1; honest G2 unsupported result |
| O03 | Draining and Owner clearance | All mode/operation combinations valid; Runtime cannot set/clear mode; explicit fresh Owner CAS/audit, rollback/uncertain result handled. Idle/rebind/restart/new Session/suspension/reactivation cannot clear Draining. Underlying operation remains visible; no role mutation or external work-control claim. | G1 native/API |
| O04 | Invalid, repeated, old, unknown and stale observations | No false freshness from cached per-dimension sample; newly healthy Connector cannot refresh stale context/execution. 30-second proposal independent of lease; connection can remain valid while samples stale. | G1 |
| O05 | Busy/specification and UI semantics | v2.4 amendment identified; Busy never creates/updates WorkAssignment, participation, permissions or role occupancy. Five separate dimensions identify report/source versus Owner request and enforcement limits. | G1 |
| O06 | Observer reconnect versus actual context generation | New observer UUID does not fabricate new context incarnation or stale unrelated profiles; fresh sample after loss, old notifications discarded. Known-generation fixture changes invalidate correct profiles; actual Codex unknown generation remains explicit/Inconclusive for dependent applicability, with fresh Available/Busy still shown. | G1, G2 honest public-interface limit; B1 resolved |
| M01 | Agent and Runtime declarations, schema bounds/unknown fields/duplicates | Correct subject, explicit integration/Agent kind, actual declaration/implementation/publishing sources, bounded eight-entry unpublished proposals/technical reports within 4 KiB; no self-publication. Independent format/wire version; no messaging or privilege. | G1 |
| M02 | Immutable revisions and competing Owner publications | UUID/ordinal/current-head CAS and exact FKs; one winner; rejected SQL history mutation; all original revisions retained. | G1 actual PG |
| M03 | Capability/result/attestation provenance | Exact revision/kind/subject/criterion/source/binding/evidence digest; distinguish producer, verifier and accepting Owner with tested/recorded times and fresh audit. Adapter conformance pass cannot become Agent demonstration or claim Owner identity. | G1 |
| M04 | Every D5 invalidation-matrix row and initial age rule | Relevant manifest/adapter/schema/config/context/key/cert/association/epoch changes invalidate applicable result; irrelevant key change need not expire pure structure. Stable structural test remains applicable after 24 hours; original Session cutoff stays. Unknown required factors inconclusive; heartbeat/read/Owner reconfirmation cannot rerun or refresh a test. | G1 |
| M05 | Later verification failure/unsupported/inconclusive result | Declaration/history retained; older pass cannot remain green; capabilities never grant Project permissions or change roles. | G1 |
| M06 | Actual Agent capability acceptance | Real context-observation evidence identifies exact context/source as integration evidence. Any Agent-demonstration claim needs actual separately approved operation, criterion and public result; no implication of universal competence or access. | G2 |
| M07 | Latest failure, attestation withdrawal and imported old report | Current failed/unsupported/inconclusive/invalidated result suppresses old green; older imported pass cannot clear it or a different criterion's failure. Source-prefill cannot spoof authenticated acceptance. History remains; no generic runner or remote evidence fetch. | G1 |
| R01 | Actual PG dump with valid presence/evidence, later revocations/manifest changes, historical restore | Current protected v2 inventory retained; obsolete Sessions/proofs denied on first request, fresh app/pool start and completed recovery; no current green status from restored observations/evidence. | G1 actual PG |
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
or unresolved material policy. Bring a concrete proposal to Craig; do not grant
yourself a fallback or advance to Pass 5/Communication Core.

After acceptance and Craig's merge, stop. No production activation is implicit.
