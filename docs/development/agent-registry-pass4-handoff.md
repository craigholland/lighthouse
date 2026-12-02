# Pass 4 implementation handoff — gated

Future Implementation Engineer: **Dot**. Lead/independent implementation reviewer:
**Codex**. Architecture, implementation release, operational acceptance and merge:
**Craig**. Target branch: `development`.

**Do not start implementation from this document or the existence of its Issue.**
This is the prepared assignment for the Owner's design review. Craig must approve
or explicitly resolve [D1–D5](agent-registry-pass4-design.md#1-decisions-for-craig)
and release the Issue against the exact documentation commit. No live permission is
implied by a design merge or an implementation release.

## 1. Objective, references and verified starting point

Implement one provider-independent Runtime Connector boundary with an initial
Codex adapter, protected client recovery, authenticated heartbeat/renewal,
independent presence/context/operational state, immutable capability manifests and
verification evidence, and native Owner status/management.

Read the [investigation](agent-registry-pass4-investigation.md),
[technical design](agent-registry-pass4-design.md),
[Specification v2.3](../architecture/agent-registry-identity.md),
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
| G1 — implementation | After release: bounded source/migrations/tests/UI, fake provider observations, disposable PG/PKI/Caddy/Windows helper tests; no real Agent context/turn or production enrollment. | Craig approves D1–D5 and explicitly releases the Issue at the documentation SHA. |
| G2 — actual Codex integration acceptance | Exact separately selected Runtime/Machine/certificate/key, App Server context, temporary scope and bounded Owner-operated Agent activity. | A concrete packet with versions/IDs, sandbox/repository, requested activity, limits, cleanup and residual state, separately approved by Craig. No inherited permission to log in or invoke a model. |
| G3 — production activation | Production identities/keys/certificates, Connector run, ingress cutover and migrations. | Separate reviewed operational proposal and explicit Craig authorization. |

The separate App Server **context choice** is accepted; no actual binding has
been selected or provisioned. Do not start that context as a consequence of this
handoff. The Owner's Agent host owns reasoning, provider access and approvals.
No Dot/Claude adapter, messages/acknowledgements, WorkAssignment, RoleAssignment,
ProjectRole persistence, routing, automatic selection/handoff, model invocation,
provider login, firewall change, live vault/PKI/data change, autostart or deployment.
Keep Craig's current Windows account/session and separate agent App identities.

## 3. Dependency-ordered implementation

Prefer one branch `dot/agent-registry-pass4` and one coherent implementation PR.
Use the five slices below as internal commit/checkpoint boundaries. Explain a
material need for multiple PRs before starting them; do not create an implementation
backlog of independent workers. Dot owns integration, not merely individual tests.

| Slice | Concrete work and affected families | Evidence before building onward |
| --- | --- | --- |
| 1 — contracts, binding and custody | Native domain/errors, frozen service models, consuming Protocols; outer Connector composition; immutable integration binding; Windows helper/journal implementation. Use `domain/`, `services/contracts/`, `services/models/`, `infrastructure/adapters/windows/`, `integrations/`. | Exact-key/leaf selection, DPAPI/ACL/atomic journal/lock and corruption tests; no key export/plaintext; original Pass 3 client lifecycle reproduced. G1 uses synthetic identities only. |
| 2 — Codex observation | `infrastructure/adapters/codex/`; explicit local control-socket attachment using native framing; metadata-only exact context; independent observer/heartbeat tasks and finite diagnostics. | Installed help/schema pin, empty-host native transport, loss/timeout/unsupported-schema tests. Actual loaded/busy/waiting context is G2, not a fake pass. No host-control RPC or TCP fallback. |
| 3 — current lease and presence | Append Alembic revision(s) after actual head; Session presence/cache/admission/change-history records and narrow grants. Extend current Session readers, presence service, Runtime routes/signature lists/Caddy candidate and lifecycle invalidation. | Real PG sequence/expiry/lock/replacement/migration races and nonrenewing recovery; original receipt/cutoff retained, >24-hour live Session supported. Existing Windows/Linux wire cases still pass. |
| 4 — capabilities and recovery | Manifest aggregate/revisions/evidence, Owner services/native actions/UI forms, immutable provenance/applicability; public trust inventory v2 and manifest high-water/gaps across backend/operator/receipts. | Competing publication, atomic audit, immutable SQL grants, stale evidence, real historical restore and no-restore recovery with populated Pass 4 state. No old green presence/evidence on first request. |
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
  design §6. Retain combined issuance/outstanding budgets across both proof stores.
  Routine nonces and counters are bounded; no permanent operation/audit per pulse.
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
- Capability publication and verification follow D4. Declarations never grant
  permissions or silently become independent Agent-confirmed results. Runtime
  adoption mismatch, stale verification and later failures remain visible.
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
| C03 | Healthy Connector, available context | Actual exact loaded context is observed and provenance/freshness displayed; a stored unloaded thread is unavailable. | G2 |
| C04 | Healthy Connector, context unavailable/stopped | Explicit Owner stop/unload of the selected test host/context; heartbeat remains accepted while context becomes unavailable/unknown. EOF is not claimed as a physical-exit witness. | G2 |
| C05 | Waiting for human approval/input | Actual pending provider request/flags for the exact context; Awaiting input shown; Connector does not answer it. Owner host handles the request. | G2 |
| C06 | Hung reads, unsupported version/schema, malformed payload, unrelated context | Finite timeout/Unknown; unrelated events ignored; no raw content retained; heartbeat independent; no fallback socket/host/provider. | G1; G2 controlled host loss |
| S01 | Initial authentication and Session | Existing enrollment, exact-key/cert/fence, original receipt and one active slot; wrong tuple/secret/transport rejected. | G1 actual PG/TLS/Windows |
| S02 | Heartbeat and renewal | Signed exact tuple/nonce/sequence; last accepted time and +60-second current lease; immutable original receipt/fence unchanged. | G1 actual PG/TLS |
| S03 | Busy 45 minutes/hours; receipt retention passes 24 hours | No Busy timer; actual PG historical fixture with expired creation receipt but eligible renewed Session; inspection/heartbeat still work with Session hash; operation recovery cutoff still 410. Also a bounded real busy Agent interval. | G1, G2 real interval |
| S04 | Four missed pulses, interruption, expiry and post-expiry heartbeat | Diagnostic threshold does not add grace; fresh DB time determines expiry; late pulse/recovery/inspection cannot revive it. | G1 |
| S05 | Expiry/certificate/nonce/Owner deadline during lock wait | Independent real PG connections hold relevant locks; final fresh clock denies after wait, without partial renewal/state/audit. | G1 actual PG |
| S06 | Revoked originating key, revoked certificate on established TLS, suspended parent/Runtime/Machine, closed association | Current authority rechecked for every pulse/recovery/inspection; an alternate leaf/key never substitutes for the original binding. | G1 actual PG/TLS |
| S07 | Concurrent heartbeats, duplicate intent, nonce replay and mismatched sample/sequence | At most one next sequence; no double extension; challenge issuance alone has no authority/invalidating effect; bounded shared budgets survive restart. | G1 actual PG |
| S08 | Heartbeat vs replacement, key rotation and Machine migration | Either serialization winner has the prescribed result; old fence never renews after activation; legitimate prior renewal does not silently rebase/cancel the exact replacement. | G1 actual PG |
| S09 | Heartbeat vs lifecycle suspension/retirement/reactivation | No stale renewal after cascade; history retained; reactivation never resumes the old Session. | G1 actual PG |
| S10 | Lost heartbeat response after commit; before commit; delayed old request | Fresh signed recovery returns original receipt without renewal, or establishes nonacceptance and invalidates old proofs; delayed mutation then fails. Superseded history is reported honestly. | G1 actual PG/wire faults |
| S11 | Connector crash/restart and Machine sleep | Original execution/operation survives protected journal; confirmed Session uses current inspection; uncertain creation/replacement uses original recovery; no competing Session/takeover. Expired or missing material holds. | G1 native/PG; G2 controlled restart |
| S12 | Native transport and proxy boundary | Real non-exportable CNG + Schannel Machine TLS through candidate Caddy, strict fixed origin/name/root; missing/wrong leaf, headers/framing/routes and unpinned upstream denied. Backend/DB not LAN-published. | G1 disposable Windows/Linux |
| J01 | Journal plaintext/ACL/reparse/corruption/tampering/competing process | No secret on disk/logs/arguments; wrong scope/binding/epoch and malformed data fail closed; independent process lock and interrupted atomic replacement tested. No credential/key export. | G1 native Windows |
| J02 | Helper stalls or transport timeout | Bounded own-process cleanup; cancellation means uncertain, not rolled back; Agent host not killed; lifecycle resume never fabricates current authority. | G1, G2 host independence |
| O01 | Idle, Busy, Awaiting input | Recognized source and fresh samples; valid skipped transitions tolerated; no task-progress or WorkAssignment record inferred. | G1 model, G2 actual provider |
| O02 | Paused | Generic authenticated contract accepts only explicitly supported evidence; Codex goal-paused/stalled status does not masquerade as execution pause. Initial real-adapter limitation displayed. | G1; honest G2 unsupported result |
| O03 | Draining and Owner clearance | Fresh Owner intent persists, Runtime cannot clear it, underlying execution remains visible; no assignment/role mutation or external host-control claim. | G1 native/API |
| O04 | Invalid, repeated, old, unknown and stale observations | No false freshness from replayed cached sample; 30-second proposal evaluated independently of lease; connection may remain valid while observations are stale. | G1 |
| M01 | Agent and Runtime declarations, schema bounds/unknown fields/duplicates | Correct subject, strict finite document; independent format/wire version; invalid input no state/audit success; no messaging implementation or privilege. | G1 |
| M02 | Immutable revisions and competing Owner publications | UUID/ordinal/current-head CAS and exact FKs; one winner; rejected SQL history mutation; all original revisions retained. | G1 actual PG |
| M03 | Capability verification provenance | Exact revision/capability/subject/source/adapter/environment/epoch/evidence/verifier/tested-time; Runtime self-certification cannot become Owner verification. | G1 |
| M04 | Changed manifest, adapter/version/schema/config/context/epoch or age | Old evidence preserved but inapplicable/stale; fresh heartbeat alone cannot refresh a verification. Agent-level evidence never certifies all Runtimes. | G1 |
| M05 | Later verification failure/unsupported/inconclusive result | Declaration/history retained; older pass cannot remain green; capabilities never grant Project permissions or change roles. | G1 |
| M06 | Actual Agent capability acceptance | At least context-observation evidence identifies exact intended Agent context and source; any functional Agent claim uses separately approved actual activity, not a fake/adapter acknowledgement. | G2 |
| R01 | Actual PG dump with valid presence/evidence, later revocations/manifest changes, historical restore | Current protected v2 inventory retained; obsolete Sessions/proofs denied on first request, fresh app/pool start and completed recovery; no current green status from restored observations/evidence. | G1 actual PG |
| R02 | Exceptional Owner recovery without restore | Same populated trust retirement/stale applicability as R01; routine login/logout/fresh verification leave epoch/trust unchanged. | G1 actual PG |
| R03 | Missing/old/oversized/mismatched inventory; failure or lost recovery receipt | No truncation/guess; held closed; exact digest and version checked across private operator/backend; reconcile committed receipt without repeating recovery. | G1; private Hello/UAC still separately gated |
| R04 | Post-backup missing revision/evidence identities | Known high-water reserved, gap recorded honestly, historical content retained where available; Owner reconfirmation/new evidence required; no invented lost revision. | G1 actual PG |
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
