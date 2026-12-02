# Pass 1 Handoff and Technical Preflight

Date: 2026-12-01. Lead: Codex. Implementation: Dot. Acceptance and merge: Craig.

Status: Implementation authorized; preliminary dependency check passed. Native,
operator, persistence and deployment acceptance remain open. No live changes made.

## Authority and delivery

The [Owner handoff](agent-registry-pass1-handoff.md) authorizes only Pass 1 code and
disposable testing under [Specification v2.3](../architecture/agent-registry-identity.md)
and the [selected technical design](agent-registry-pass1-design.md). The
[roadmap](agent-registry-roadmap.md) supplies later sequencing, not authorization
for Passes 2–5. The Owner handoff is copied without substantive edits; only line
endings and trailing whitespace are normalized. The uploaded original is preserved.
Its SHA256 is `94b47baecbd681e79e627d3819d0f517f923a1c951973b91eb68d94af7e45312`.

GitHub and an authenticated fetch both confirmed development at
`9e69ea208e9db821aa05ff8169b46c3781f8eb77`, source tree
`4841a8886decb8c6f2dcb1f048d77498beac4e4b`. No baseline delta was present.
The existing planning checkout contains these documents but no production changes.

Dot must use its own checkout and App identity. Fetch development again, inspect any
delta and preserve existing work. Start one new feature branch from the verified
head. Import the exact documentation preparation commit from
`codex/agent-registry-roadmap` after reviewing it; do not use an old review checkout
as the implementation baseline. Include these documents and the complete feature
in one Dot-authored PR targeting development. No separate planning merge is required.

Codex independently reviews actual implementation, security boundaries, migrations,
transaction/concurrency behavior and evidence against the exact final PR head.
Craig accepts and merges. Publishing an Issue does not prove that Dot has received
or claimed the assignment; automatic dispatch remains unimplemented.

## Scope interpretations identified before implementation

- Handoff Sections 6.10 and 9.12 describe Runtime authentication, renewal and
  enrollment rejection during restoration. Section 8 expressly prohibits their
  implementation in Pass 1. Test fail-closed nonadmission of unsupported Runtime
  requests with test-owned input; do not create Runtime models, keys or enrollment
  services to exercise them. Actual persisted Runtime credential reconciliation
  needs the later Runtime implementation and must not be reported as Pass 1 proof.
  Report this evidence limit explicitly in the final PR; do not silently mark
  future credential tests as executed or defer a required test without approval.
- Section 9.14's Project modification coverage applies to the existing descriptive
  update service under authenticated application authority. It does not authorize
  a new Project editing UI or general update/delete HTTP API. Preserve the existing
  immutable repository/account association and use existing business operations.
- The former proposed-design status is superseded by the Owner implementation
  handoff. Live bootstrap, permanent ACL/PKI setup and cutover remain unapproved.

## Completed preliminary checks

### Repository and Windows availability

The existing locks contain `windows==0.62.2` and `reqwest==0.13.5`. Their explicit
features and compiled interop are still implementation preflight work. The current
Tauri configuration lacks HTTPS-scheme configuration; the existing Caddy upstream
is plaintext. These are the expected changes, not implemented capabilities.

Earlier read-only design investigation on Windows 11 Pro build 26200 reported
WebAuthn API version 9 and user-verifying platform authenticator availability
(`HRESULT=0`, available). A separate Python 3.15.1 Windows venv installed WebAuthn
3.0.1 and passed synthetic assertion checks. These establish library/API availability,
not real Windows Hello, actual packaged origin or native credential custody.

### Actual Linux dependency check

Checked source: development commit above; unchanged `requirements-runtime.lock`.
Used the already-running WSL Ubuntu-22.04 Docker Engine 29.0.0. An initial probe
of the stopped Ubuntu-KEVEN registration failed because its registered disk path
is missing; no repair or restart was attempted. The active environment worked.

Disposable container base, identical to the existing Linux/backend Dockerfiles:

```text
python:3.15.1-slim-bookworm@sha256:57f8539684eacb0932ead2cb9ed1f5fc9a5995a0ed6a8cd48d6819804c9133e6
```

Actual Linux: x86_64, glibc 2.36, WSL2 kernel 6.6.87.2. Python 3.15.1, GCC 12.2.0.
Container had all capabilities dropped, no-new-privileges, one CPU, 768 MiB memory,
no production networks or credentials, and only the runtime lock mounted read-only.
`--rm` removed it after execution. A venv lived entirely inside the container.

Commands executed there:

```sh
python -m venv /tmp/owner-probe
/tmp/owner-probe/bin/python -m pip install --only-binary=:all: -r /tmp/runtime.lock webauthn==3.0.1
/tmp/owner-probe/bin/python -m pip check
/tmp/owner-probe/bin/python -m pip freeze
```

All 20 existing runtime pins remained unchanged. Eight additional packages resolved:

| Package | Version |
| --- | --- |
| webauthn | 3.0.1 |
| cbor2 | 6.3.0 |
| cffi | 2.1.1 |
| cryptography | 50.0.2 |
| pycparser | 3.12 |
| pyasn1 | 0.6.5 |
| pyasn1-modules | 0.4.2 |
| pyOpenSSL | 26.4.0 |

Results: installation succeeded using wheels only; `pip check` reported no broken
requirements. Imports and registration/authentication option generation succeeded.
Six assertions checked RP ID, platform attachment, required registration UV, exact
ES256 algorithm list, attestation none, and authentication RP ID/required UV.
FastAPI remained 0.165.0 and Pydantic remained 2.14.4. No tracked dependency files
were changed by this probe. Dot must pin and verify the complete implementation
closure in both locks; this probe is not a substitute for the full Linux test suite
or signature verification through an actual Windows credential.

## Remaining preflight and dependency order

Before substantial feature implementation, Dot should complete the bounded native
and deployment feasibility checks in handoff Section 5. Prepare the packaged debug
test harness first, with exact origin checks and test-only material. Report material
incompatibilities before changing an approved security boundary.

| Work | Required evidence or dependency |
| --- | --- |
| Packaged native bridge | Actual main-window URL, HTTPS scheme, constrained IPC and compiled Windows WebAuthn interop; public results only. Actual Hello follows explicit Craig approval. |
| Native/backend TLS | Disposable CA/server certificate and fixed loopback destination; reject bad CA/host/expiry/chain, redirects/proxies and plaintext fallback before sending a bearer. |
| Control directory | Disposable protected directory, actual elevated/unelevated privilege tests, read-only backend directory mount, atomic replacement visibility and durability through WSL. Prepare any required elevation step for Craig first. |
| Caddy upstream | Disposable verified HTTPS upstream, only public backend CA added, unchanged two health GETs, updated strict deployment preflight. No permanent cutover. |
| Durable authority | Append Alembic revisions after 20261130_02; singleton Owner, epochs, operation states, independent UUIDs and least-privilege grants. Prove fresh and populated upgrade preservation. |
| Services and audit | One injected Session/TransactionManager, state plus audit atomicity, actual runtime-role restrictions, fresh authority at final writes and no connection retained over external I/O. |
| Existing administration | Native-only authenticated transport behind typed clients, read-only GETs, explicit keep-alive and fresh one-use grants; preserve identifiers, uncertainty handling and drafts until lock/logout. |
| Recovery and restore | Disposable PG/Bao artifacts and control records; crash points, lost acknowledgements and obsolete Owner authority denied before/during/after reconciliation. Preserve permanent Owner UID. |

The sequence is internal to one coherent feature PR. It does not authorize separate
implementation milestones, an unrelated framework or early live deployment.

## Operational gates and review evidence

No real Owner credential, recovery code or production trust material was created.
No live service was stopped, restarted, migrated or reconfigured. No existing
Project, Repo Account, GitHub authorization or vault content was changed.

Interactive Windows Hello needs Craig's explicit approval even for disposable
credentials. Present a ready harness, exact test cases, effects and known-credential
cleanup first. Permanent operator/control provisioning, actual bootstrap/recovery,
live restores, PKI/Caddy cutover and service restarts need separate concrete approval.

Final evidence must identify exact commands, OS/interpreter/library versions,
checked source head, actual SQL role, executed cases and unexecuted cases. Unit/fake
results do not establish Windows ACLs, native authentication, PostgreSQL concurrency,
actual TLS or restoration acceptance. No CI evidence is claimed.
