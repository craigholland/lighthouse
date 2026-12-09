# MVP-02B native enrollment

This pilot adds registration of the local Machine and Node, Agents and Runtimes,
and one-time native key save. It does not install a key in a Runtime, authenticate
a Runtime, launch an Agent, run a model or change the deployed stack.

## Local pilot

Use an isolated PostgreSQL 17 database migrated at `20261206_01` and run a
single Backend process with the **Backend** database role, not the migration or
operator role. Use the [PostgreSQL provision/grant boundaries](../postgresql.md#mvp-02b-registry-persistence-handoff).
Existing Project metadata routes and GitHub/OpenBao operations are unchanged.
Do not point the pilot at an existing ordinary database or vault.

From the repository root, in the locked Python development environment:

```powershell
python -m pip install -r requirements-dev.lock -r requirements-contracts.lock
$descriptor = Join-Path ([IO.Path]::GetTempPath()) ("lighthouse-" + [guid]::NewGuid() + ".pb")
python tools/generate_native_bindings.py --descriptor $descriptor
Remove-Item -LiteralPath $descriptor
```

The generated Python `lighthouse/` namespace is ignored, contains no secrets
and is consumed by the pilot Backend entry point. Rust builds the same schemas
using locked Cargo dependencies and vendored protoc. With the explicitly
configured files below, start the native Backend from the repository root
with `python -m src.backend.services.api` and Tauri normally from
`src/frontend`. The existing Compose stack does not publish the enrollment
listener. Node deployment and independent Node service authentication are later work.

| Private process configuration | Backend | Desktop Rust |
| --- | --- | --- |
| `LIGHTHOUSE_ENROLLMENT_PORT` | Optional, default `50051`; listener binds only `127.0.0.1` | Same loopback port |
| `LIGHTHOUSE_ENROLLMENT_TLS_CERT_FILE` / `LIGHTHOUSE_ENROLLMENT_TLS_KEY_FILE` | Certificate chain and protected server key; certificate valid for `localhost` | Not used |
| `LIGHTHOUSE_ENROLLMENT_CA_FILE` | Not used | Explicit trusted CA chain; no TLS verification bypass |
| `LIGHTHOUSE_ENROLLMENT_TOKEN_FILE` | File with one installation-specific, randomly generated ASCII bearer (32–256 characters) | Same credential from its protected local copy |

Provide operator-protected files accessible only to their intended process,
outside Git and WebView state. This does not add Owner login or use a Runtime
PEM for native-client authentication. Do not set alternate gRPC trace or key-log
settings on a credential flow. Absent enrollment configuration leaves the
ordinary HTTP Backend unchanged. Partial Backend configuration fails rather
than enabling an insecure listener. Browser Agents remains non-enrolling.

In native **Agents**, initialize the local Machine/Node, add an Agent, and add
a Runtime under it. Choose a protected local NTFS folder in the native picker;
the command saves only `<runtime_uid>.pem` and refuses overwrite. Back out before
selecting the directory to cancel without issuing. If replacing, confirm the
old key will be revoked and choose a different directory if its file is present.
Keep the file private and place it manually in the intended Runtime context
when that integration is authorized. Never paste its contents into a prompt.
A saved file means **awaiting authentication**, not proof; the Backend returns
`UNKNOWN` until it has its future Node proof adapter. On an interrupted or
uncertain result, inspect the registry and destination before deciding whether
to replace; there is no recovery download or silent repeat.

Windows creates a protected DACL at exclusive creation and checks the filesystem
supports persistent ACLs before writing. The save command returns only Runtime
UID, credential UID, basename and save outcome. Only KEVEN/Windows is in scope
for real file protection. The UI and infrastructure make no other host claim.

## Disposable verification

Use the existing native project build and tests with locked Cargo. An optional
end-to-end Rust test exercises the same post-picker native command over actual
loopback TLS and PostgreSQL; it is ignored in a standalone Rust test run. The
PostgreSQL test launches it only when supplied the Windows test executable
from Cargo's `--no-run` output. The script uses a fresh portable PostgreSQL 17
cluster on an unused loopback port, not a registered Windows service.

```powershell
cargo test --locked --manifest-path src/frontend/src-tauri/Cargo.toml
cargo test --locked --no-run --manifest-path src/frontend/src-tauri/Cargo.toml
pwsh -NoProfile -File tests/run_registry_pg_windows.ps1 -PostgresBin <pg17-bin> -Python <venv-python> -NativeTestExecutable <cargo-test-executable>
npm --prefix src/frontend run build
npm --prefix src/frontend test
```

Inspect real database grants for migrate/Backend/Node/Admin, Project backfill,
different database-level denials, audit/credential replacement, TLS and wrong
authority rejection, one-time redemption, save facts, restart and final teardown.
TLS material and Runtime credentials are synthetic. The Rust test inspects
the actual DACL and proves create-new never overwrites. The UI test exercises
the React/IPC input boundary without an interactive folder picker. Actual Owner
operator acceptance, provider-specific manual placement, Node proof and any
live deployment are outside this increment.
