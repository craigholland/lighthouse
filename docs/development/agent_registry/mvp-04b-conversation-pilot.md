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
- Keep the native enrollment listener and Tauri on the same unused
  `LIGHTHOUSE_ENROLLMENT_PORT=50051`; leave the Node HTTP port on 8001. Give the
  native Backend the same disposable database and Node proof target/CA/service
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
Model replies and successful transport do not imply READ. Broader queue
reconstruction and ordinary retry policy are MVP-05 work.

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
per-operation budget. Do not assume that repeating the command resets the
approved total.

A first start establishes the retained context with one short SDK bootstrap.
Record the emitted Claude context ID and use `--session-uid` with the same
profile and workspace on restart. A missing saved context is a stop, not a
fallback to another one. The adapter renews its Node Session independently of
the SDK and reports only its own known busy/idle state. The six role-safe
Lighthouse tools use that same Session. User-input history supplies DELIVERED,
while the explicit READ tool supplies consumption evidence. A reoffer is
history-only even when the original input really was not submitted; absence
cannot resolve that uncertainty.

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
