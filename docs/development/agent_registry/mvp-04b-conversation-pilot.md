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
