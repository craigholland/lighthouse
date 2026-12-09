# Disposable MVP-04 conversation pilot

Use the [MVP-04 capability acceptance outline](https://github.com/craigholland/lighthouse/issues/86)
and [approved host contract](agent-registry-nodes-communication-spec-v3.md#76-mvp-04a-conversation-handoff).
This is a disposable KEVEN workflow, not an instruction to change the Owner stack,
Caddy, host settings, or any existing desktop conversation.

## Setup and wiring

- Use one isolated PostgreSQL 17 database migrated to head, Redis and the
  CA-verified Node service. The [Node pilot](mvp-03b-node-pilot.md) documents
  the private networks, explicit loopback ingress overlay and TLS resources.
  Do not run the ordinary stack beside a fixture that would collide with it.
- Use the native Backend and Tauri default port 50051 or set matching overrides.
  Leave Node HTTP on 8001. Give the native Backend the same disposable database
  and Node proof target/CA/service
  bearer needed for verified Owner communications. Use a disposable dev-Vite
  proxy to the fixture's metadata HTTP port; verify the expected labeled Project
  is shown before creating roles or sending a message. Do not use the ordinary 8000
  API or commit a Vite/CSP override.
- Register the Runtimes and save each enrollment file using the native Owner
  flow. Provision keys manually in their operator-controlled private locations.
  Use separate Runtime UIDs, keys, dedicated retained contexts and role
  assignments. Assign all three message permissions explicitly for this pilot.
  Saving a key is not authentication. Runtime signing and heartbeat are native
  integration operations, not model instructions.
- Use the normal Codex account flow in Codex itself from an explicitly selected operator
  profile and a separate read-only demonstration workspace. No existing desktop thread is
  attached. Do not copy or read account credential files. Use only installed
  software and generated bindings from the current checkout.

From the isolated checkout, with its locked Python and generated gRPC bindings:

```powershell
python -m src.backend.infrastructure.adapters.codex_runtime --codex-executable $CodexCli --codex-home $PilotCodexHome --workspace $ReadOnlyWorkspace --target localhost:50052 --ca-file $NodePublicCA --runtime-uid $RuntimeUid --key-file $RuntimeKeyPath
```

Retain the emitted context ID in the operator's private configuration. To
resume it after stopping the adapter, add `--thread-id $RetainedContextId`.
Do not point either adapter at the other Runtime's context or key. Never
paste tokens into MCP configuration, tool inputs, command output or evidence.
The local MCP child uses the current Session through the inherited environment;
it does not read the key or authenticate another Session. No host listener or
automatic background service is installed.

For the single-context disposable verification fixture, run from the checkout
root with the locked Python environment and generated bindings. First confirm
that the module parses and displays help without starting a fixture:

    python -m tools.verify_codex_round_trip --help

For an authorized run, use the same module form with the operator-supplied
arguments and a fresh artifact directory. Do not invoke the file as a script.

## Demonstrate in order

1. Owner sends one small message to the Codex A role. Confirm the exact Message
   appears as user input in that managed context, an explicit consumption tool
   records READ, and the attributable reply appears in native Owner history.
   Inspect the original Message UID and reply correlation.
2. Keep A authenticated, then start B with distinct Runtime identity and retained
   context. Ask A to send a brief role-addressed message to B and have B reply.
   Verify concurrent Sessions, attributable reply, and that no other Runtime
   identity appears in ordinary tool results. Reasoning need not overlap.
3. Retry the same prepared Message after a confirmed acceptance or uncertain
   outcome; do not prepare again to recover an unknown submission. Inspect
   accepted history and the retained attempt before acting on an uncertainty.
   If a history read exceeds its response budget, request a smaller limit;
   the application does not silently drop attribution from a page.

Poll one offer at a time only when the managed context is idle. Busy or approval
states do not authorize steering or an automatic approval. If local input is
ambiguous, stop rather than resend it; the journal retains the original
attribution and PENDING responsibility. A fresh Session can acknowledge the
original recorded correlation; reconnect does not authorize a new handoff.
Model replies and successful transport do not imply READ. See [the current Node
contract](agent-registry-nodes-communication-spec-v3.md#722-ar-13a-journal-driven-delivery)
for journal-driven recovery; Redis Stream reconstruction is no longer used.

Record the exact checked head, fixtures/cleanup, actual Codex and SDK versions,
both role paths, receipt evidence and any unsupported step in the implementation
PR. Static schema and synthetic transport checks are not actual Agent or Owner
GUI proof. Do not run later MVP capabilities as part of this pilot.

## Claude Code companion pilot (MVP-09)

Use the optional host-only requirements in `requirements-claude.lock`. From the
checkout root, first run `python -m src.backend.infrastructure.adapters.claude_runtime --help`.
The manually launched adapter takes its selected Runtime UID, exported Ed25519
key file, verified loopback Node target and CA, isolated workspace and private
Claude profile directory. Supply the approved model and a positive SDK budget.
For the provider credential, pass the path to the Owner's current-user Windows
DPAPI-protected SecureString text, not its contents. Keep the profile and both
key files outside the model workspace; provider credential storage also stays
outside Git. The host reserves actual provider invocations separately from this
SDK client budget. The pinned streaming client can spend across multiple
Node Messages; do not reset its budget per Message or assume that restarting
resets the separately approved aggregate allowance.

A first start establishes the retained context with one short SDK bootstrap.
Record the emitted Claude context ID and use `--session-uid` with the same
profile and workspace on restart. A missing saved context is a stop, not a
fallback to another one. The adapter renews its Node Session independently of
the SDK and reports only its own known busy/idle state. The six role-safe
Lighthouse tools use that same Session. User-input history supplies DELIVERED,
while the explicit READ tool supplies consumption evidence. Only an explicit
Node new-input offer can start work. An evidence-only offer may check retained
history, but a miss cannot resolve uncertainty.

For the Lead's bounded live check, start from a clean reviewed head and run
`python -m tools.verify_claude_round_trip --help` before the actual invocation.
The driver needs the existing native save test executable, the separate local
Codex executable/profile, the approved Claude model/budget and a fresh artifacts
directory. The Lead launcher supplies the provider credential only to the
driver process via `LIGHTHOUSE_FIXTURE_CLAUDE_API_KEY`. Do not pass it on the
command line or log it. Use cached disposable images, leave existing listeners
alone and capture the actual Python exit immediately. The driver checks real
Owner READ/reply, an attributed Claude/Codex exchange, and a controlled receipt
cut followed by same-context reoffer with no query. Heartbeat overlap is
observed during a fixture-delayed real READ tool call, not claimed during an
uncontrolled long reasoning turn. No GUI or ordinary deployment is exercised.

Claude can confirm exact retained input while the same SDK turn is still active.
That does not acknowledge READ or finish the task; the adapter stays BUSY and
keeps renewing its Node Session until the turn settles. Override the finite
defaults with `--task-timeout-seconds` (300) and `--max-turns` (8) when needed;
keep the separate `--max-budget-usd`. A missed early lookup may still yield
exact evidence after settlement. An uncertain outcome is never replayed.

### Opt-in Claude software work

Without `--work-config`, the Claude Runtime has only the six Lighthouse
communication tools. To opt in, pass a private JSON file outside the selected
workspace with `check_argv` (a fixed argument list starting with an absolute
executable) and `check_timeout_seconds` (finite and positive). The existing
`--workspace` selects the checkout. In an active turn the native Read/Edit
hook allows only existing files inside it. The separate `mcp__work__check`
tool runs the configured check without model arguments, a shell, stdin, or
inherited provider or Session credentials. This is trusted-workspace scoping,
not an OS sandbox. Use a disposable checkout and keep credentials outside it.
For both Claude and LM Studio, configure a foreground Check that waits for its
children; do not launch detached or background tasks. Settlement requires the
direct command to exit and captured output to reach EOF within the bounded wait
or cleanup. This does not prove process-tree termination.

A settled turn limit leaves work incomplete; a new explicit Message can use
the same verified healthy context. SDK budget exhaustion stops the client.
Resume the same context only explicitly with a separately approved remaining
budget. Neither case automatically replays work. An ambiguous interruption,
unsettled work, or lost context is still a stop. Existing DELIVERED and READ
evidence is not undone by unfinished work.

### Opt-in LM Studio software work

Pass `--workspace` and `--work-config` together to expose local Read, exact
Edit, and fixed Check through the existing LM Studio Responses loop. Use the
same private JSON Check settings as Claude, with the configuration, key, CA
and checkpoint outside the disposable workspace. File arguments are relative
to that workspace; Edit replaces one exact occurrence in an existing text
file. Without both options the Runtime remains messaging-only. No shell,
new MCP endpoint or operating-system sandbox is provided. If an edit lands
before interruption, retain the changed file and dirty checkpoint; restart on
the same binding must refuse before claiming or executing work.

LM Studio shares a limit of 16 tool calls and a 180-second budget per turn
across messaging and work tools. Each Responses request allows up to 4,096
output tokens, including reasoning; this is not a cumulative turn token cap.

The [tested Windows work profile](https://github.com/craigholland/lighthouse/pull/254)
uses the installed Unsloth GPT-OSS 20B Q8_0 GGUF (`gpt-oss-20b@q8_0`). With
LM Studio already serving on loopback, use the official `@lmstudio/sdk@2.1.0`
in an isolated operator tool, not as a Lighthouse dependency. Load a fresh
instance via `client.llm.load` with an explicit `identifier` and this `config`:

```js
{
  contextLength: 16384,
  llamaCppArgumentsOverride: {
    enabled: true,
    disabledParameters: [],
    excludeAllConfig: false,
    overrideParameters: [{ key: "--reasoning-effort", value: "low" }],
  },
}
```

This public experimental override applies only to the loaded instance.
Confirm the alias, GGUF and `getLoadConfig()` readback, then use input-only
logging (`lms log stream --source model --filter input --json`) on a controlled
input and verify `Reasoning: low` in its matching rendered Harmony system block.
Load success or a request with `reasoning.effort=low` alone is not proof.
Lighthouse does not provision this profile automatically. The bounded task,
Dot peer review and dirty-restart refusal passed on this profile; request-level
mapping, other profiles, and ordinary deployment were not verified. Windows
teardown emitted socket/transport finalizer warnings despite verified owned
resource cleanup.

### Opt-in software-task demonstration (AR-05)

Use `--allow-workspace-write` only for an explicitly configured Codex Runtime
that should take local software tasks. Without it the adapter remains read-only. Use a standalone
disposable repository with a real in-tree `.git` directory, private profile/key
paths outside it, network disabled and the selected narrow task. Opt-in grants
writes to the whole Git directory, including config and hooks, not just staging
and commit commands. Linked worktrees and redirected Git metadata are not
supported. Messages cannot enable the option. Verify the actual
source diff, seeded check and local commit independently of the linked reply.
Re-entry reports that existing commit; it does not repeat unobserved work.
On Windows the adapter selects MXC for its own launch and explicitly passes
`SYSTEMROOT` to the otherwise non-inheriting shell environment. These invocation-only
overrides do not rewrite saved sandbox defaults or relax workspace, network, or
approval restrictions.
No push, merge, general execution framework or ordinary deployment is implied.

### Manual idle-context replacement

When a retained Codex or Claude context becomes impractical, first establish
idleness through the managed host: Codex's exact thread status must be `idle`;
Claude's owned SDK turn must have produced its terminal result with no active
turn remaining. A delivery/READ receipt, stale observation or empty history alone
does not establish idleness. If idleness is unknown, pause this procedure.

Retain the old context reference and stop that idle adapter. Restart with the same
registered Runtime, key and workspace, omitting `--thread-id` (Codex) or
`--session-uid` (Claude), and verify the distinct new context before claiming work.
This is manual replacement, not migration, automatic rotation or a history fix.

Never-attempted pending work remains subject to current authority and FIFO.
Definitively NOT_ACCEPTED work still follows backoff, attempt budgets and the
adapter's reoffer policy; Codex and Claude inspect history without resending on
evidence-only offers.

For the private Dot prepared-reference check, keep the existing tunnel and app
connection. Serve the revised adapter catalog before refreshing that app's
metadata. Confirm this chat can call the UID form of the existing Submit tool;
local SDK discovery alone is not plugin evidence. Keep the exact verified
subscription and Node Session live across Prepare and Submit, then unsubscribe
and stop the owned fixture. Do not create ingress or replace keys.
Node eligibility does not guarantee new model input. Uncertain old-context attempts stay
review-required, including after Owner Retry, and cannot be sent into the new
context. Missing history is not non-acceptance. A replacement Message requires an
explicit Owner choice and positive evidence the original was not accepted and
will not later run; do not create a new UID while the original remains retryable.
The MVP still lacks an Owner action to close reviewed PENDING work.

## MVP-10B: manually operated Dot adapter

Use Python 3.15 and the optional `requirements-dot.lock` in the isolated host
installation. The Node and Backend installations remain unchanged. Enroll and
assign one Dot Runtime using the existing native flow. Use a private operator
context UUID for this approved chat; it is not provider identity or a credential.

```powershell
python -m src.backend.infrastructure.adapters.dot_runtime --help
python -m src.backend.infrastructure.adapters.dot_runtime --target localhost:50052 --runtime-uid <runtime-uuid> --context-uid <context-uuid> --key-file <saved-runtime-key> --ca-file <node-ca> --port 18743 --transport-token-file <private-local-bearer-file>
```

Point the approved existing tunnel at `http://127.0.0.1:18743/mcp` and let its
launcher inject `Authorization: Bearer` with the same local transport credential.
The token file is an operator-protected, out-of-checkout ASCII file (32-256
printable non-space bytes; a terminal newline is allowed). It is distinct from
the Runtime signing key, Node Session and Platform tunnel key. The adapter never
reads the Platform key. Keep callback destination/signing metadata in memory.
Do not print either credential or the callback body. Subscribe from the approved
existing Dot chat to `lighthouse.message_available`, matching `context_uid`.
Confirm the selected event schema is current if the plugin had previously seen
the synthetic feasibility schema. Callback 2xx is transport only. Explicit
correlated READ goes to Node; adapter heartbeats do not report Dot reasoning.
No ambiguous callback is sent again. Pause/unsubscribe before restart and establish
a fresh subscription from the same chat to resume ordinary pending work.

For the Lead-operated disposable acceptance, first run
`python -m tools.verify_dot_round_trip --help` from the checkout root. Supply
`--artifacts`, the existing native enrollment executable and approved Codex
executable/home, the private token file, a disposable `--context-uid` and
`--mcp-port 18743`. Do not start it before coordinating the private tunnel
window. The driver uses the existing WSL, PG17, Redis, TLS and native enrollment
helpers, and never loads a provider key. Wait for `subscribe-initial.json`,
pause the task at `unsubscribe-before-restart.json`, re-subscribe from this
same chat at `subscribe-after-restart.json`, then pause at
`unsubscribe-final.json`. The designated fixture cut raises after Node claim
and before callback I/O; Node retains one uncertain attempt. It is not a claim
about provider delivery during an outage. Inspect both journal snapshots, one
Owner reply, the role exchange, fresh authenticated READ and scoped teardown.

## Assembled MVP acceptance (MVP-12)

Run after the actual MVP-11 desktop migration is accepted, using one clearly
labeled disposable Compose installation and the built Tauri application. Use
the same documented TLS/native/Node configuration throughout; confirm the actual
consumer's readiness before starting the timed collaboration. Follow [#94](https://github.com/craigholland/lighthouse/issues/94)
and reuse unchanged upstream evidence rather than repeat every component test.
Keep ordinary Owner data, deployment, credentials and unrelated processes untouched.

Enroll four distinct Runtimes through the native Owner flow, manually provision
each saved key, and assign the four ProjectRoles in #94. Codex A and B may share
an Agent grouping but require distinct Runtime UIDs, keys, current Sessions,
retained contexts and assignments. Start each adapter manually using the existing
commands above; Dot's intended chat establishes a fresh verified subscription.
Use the existing protected Claude credential/budget and private tunnel; no new
account, plugin, credential scope or public ingress is introduced.

One small exchange is sufficient: Owner sends a bounded request to Codex A/Lead;
Lead sends one request to Dot, Codex B and Claude; each peer replies once to its
received Message UID; Lead acknowledges all three replies and reports once to the
original Owner Message. Each Runtime input explicitly acknowledges READ. Give
each receiving role one clear action and delimit downstream instructions as quoted
data. Keep exact prepared Messages on uncertain submission; never prepare another
UID to make an unknown result appear successful.

Use a fresh dedicated Project for this bounded exchange, capture its eight-Message
result first, then perform the additional lifecycle/recovery operations. Do not
purge retained history or filter extra Messages to fit the expected count.

Capture fresh existing Owner GetConversation/GetObservations RPC responses while
all four adapters are still operating. Call `tools.check_mvp_collaboration.check_collaboration`
with those values and the actual Runtime/role/assignment/context map. It checks
the eight-Message exchange and honest milestones/attribution; no extra Messages
are filtered away. Record actual process liveness, capture times and platforms
separately. Helper tests, registrations, transport receipt or sequential single-host
runs cannot replace the actual four-Runtime demonstration. The Owner inspects the
retained conversation and submission/delivery details in the real native UI.
A READ detail may still show the earlier diagnostic “Awaiting recipient evidence”;
use the current status, read timestamp and attribution to assess the milestone.

Use a few additional representative operations: stop Backend/frontend while
already authorized Runtimes continue a role exchange; restore Backend and read
history; suspend/enable Node and deactivate/reactivate a Project while pending
work/history/identity remain intact; restart and reauthenticate the same Runtimes
with their retained contexts. Use the existing PostgreSQL/Redis outage procedures
and verify safe explicit recovery. Preserve uncertain-attempt policy; no forced
resend, performance test, automatic orchestration or general model-obedience claim.

### Historical restoration is a separate manual rehearsal

Follow the [PostgreSQL backup/restore procedure](../postgresql.md#backup-and-restore)
and [local credential recovery boundary](../credential-storage.md#restart-recovery-and-acceptance)
using separate fresh volumes, current reviewed grants and disposable credentials.
Stop both writers (Backend and Node) before the backup. Retain one
READ Message and one never-attempted PENDING Message in that backup; revoke a
synthetic Runtime credential in the source after backup so resurrection is observable.

1. Stop Runtime adapters, Backend and Node. Restore PostgreSQL into the isolated
   replacement, verify the exact schema and effective Backend/Node grants before
   either writer starts, and use fresh/cleared Redis. Do not rewind
   rotating GitHub tokens or restore a vault. Use the current protected local
   store where its bindings remain usable; otherwise reconnect GitHub explicitly.
2. Start Backend alone. Revoke **every** restored current Runtime credential
   through existing Owner administration; RuntimeCredentialService.revoke does
   not require Node availability. Confirm completion before starting Node.
3. Start Node, set SUSPENDED, and keep adapters stopped. Inspect fresh Owner
   history, all pending work, RoleAssignments, permissions and lifecycle states.
   Discard old conversation cursors. Check preserved UIDs/attribution/milestones.
   Enumerate Projects with ALL-state `ListProjects`, including INACTIVE Projects.
   For each, call Owner `GetChanges` from an empty cursor, apply entries by Message
   UID and advance `next_cursor` until `has_more=false`, keeping the brake held.
   Review every retained PENDING row; a bounded `GetConversation` snapshot alone
   can omit older pending work and is insufficient for this complete review.
4. In a private operator console, connect to the restored database as the existing
   `lighthouse_admin` maintenance principal. In one explicit transaction, append
   one `public.administrative_audits` row: application-generated UUIDv7 `uid`,
   action `historical_restore`, actor `Owner`, restored Node UID as `resource_uid`,
   timezone-aware UTC `created_datetime`, and safe `detail` identifying the backup
   boundary, restored schema/source revision, completed credential invalidation
   and pending-review disposition. Commit and read back by that audit UID; never
   update/delete older audits or include secrets, DSNs or protected file paths.
   This is a manual maintenance append, not an application RPC or extra role.
   Generate and provision fresh keys only for Runtimes explicitly authorized to return.
5. Keep unresolved Projects INACTIVE, or Node SUSPENDED. Before enabling delivery,
   the Owner must review the entire restored pending set, including never-attempted
   work. No fabricated attempt, extra Message status or per-row hold is required.
6. Enable only after review, start authorized adapters and authenticate fresh
   Sessions for the same Runtime UIDs. With Node ENABLED and the Runtime otherwise
   eligible, verify its revoked old key and old Session are refused while its fresh
   key authenticates the same UID. Rejection while SUSPENDED proves only the brake.
   Show the pending row remains undelivered under the chosen brake and proceeds
   only after explicit review/reactivation; completed evidence remains retained.

Ordinary restart does not invalidate credentials or authorize this restore path.
This rehearsal proves documented manual recovery under trusted operation; it
does not detect out-of-band restoration or recover lost post-backup history.
Record source/backup/restore boundaries and teardown. Craig deferred macOS host
acceptance on 2026-12-07 and retained Linux/Ubuntu host acceptance. Exercise the
actual Ubuntu host enrollment/Runtime paths; Linux-container checks alone do not
establish host acceptance. Record the Ubuntu/WSL environment and its limits.
macOS remains deferred and unverified.
Craig retains final assembled acceptance. LM Studio was deferred from the MVP-12
assembled check; the later AR-02 integration and its evidence limits are described below.

Native Runtime key save uses the existing Windows protection and a Linux path
that checks the selected private directory before issue, creates an owner-only
file without overwriting, and verifies its effective permissions before confirming
save. Use the private Linux filesystem, not a Windows-mounted directory with
unverified permission behavior. On Ubuntu 22.04 under WSL2, the actual Rust
post-picker save, Dot READ and attributable reply, and fresh authentication in
the same Runtime and chat after restart were exercised. An actual Linux GUI
picker click-through, other Linux environments and macOS were not verified.

### Local LM Studio Runtime (AR-02)

From the repository root, use the existing locked Python environment and an installed
model that supports the Responses API and custom function calls. Start LM Studio on
loopback only; load the intended model and use its exact API model identifier. The
adapter does not start LM Studio, download models, or need LM Studio MCP permissions.
Register the Runtime with integration key `lm-studio`, assign the intended ProjectRole
and save its enrolled Ed25519 key through the existing native workflow. Explicit model
READ requires the role's existing `message.acknowledge` permission.

For LM Studio, Prepare returns a Message candidate and its existing UID. The model
explicitly submits that UID with `lighthouse_submit_prepared_message`; the adapter
passes the exact candidate to Node and only retains it for that turn. On Windows
with installed GPT-OSS 20B Q8_0, the [AR-02 evidence](https://github.com/craigholland/lighthouse/pull/208)
covers the Owner exchange, ordinary adapter restart with retained context, a peer
exchange using an explicit draft, and refusal after an interrupted turn. Nested
prose forwarding failed to preserve the body. Restarting the LM Studio server and
using other models or hosts were not verified.

Put the continuation in an existing owner-only directory outside the checkout. On Windows,
restrict the directory ACL before starting; the checkpoint and its sibling lock inherit it.
On POSIX the adapter rejects a directory or state file accessible to other users.

```powershell
python -m src.backend.infrastructure.adapters.lm_studio_runtime `
  --runtime-uid $runtimeUid --target localhost:50052 --ca-file $nodeCa `
  --key-file $runtimeKey --lm-url http://127.0.0.1:1234 --model $loadedModel `
  --checkpoint $privateCheckpoint --initialize
```

Use `--initialize` only for a deliberately new checkpoint. Ordinary restart uses the
same Runtime, model, endpoint and checkpoint without `--initialize`. The adapter verifies
the provider continuation with a bounded no-tools turn before claiming more work.
If the checkpoint is in flight, the continuation is unavailable, or its binding does
not match, leave the file and previous Node history intact. Review any already recorded
READ or replies; only the Owner should decide whether to start a new context at a new
checkpoint path. Do not delete the checkpoint, resend the input, or infer non-acceptance
from missing provider evidence. An adapter restart does not prove LM server-restart
persistence. Unsupported observation state remains UNKNOWN.
