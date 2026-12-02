# Pass 2 Repository Investigation and Implementation Handoff

Lead: Codex. Implementation: Dot. Acceptance and merge: Craig.

Status: Pass 2 implementation authorized by the [Owner handoff](agent-registry-pass2-handoff.md).
This preparation changes documentation only. Registry implementation has not started
in this checkout. No live service, credential, control record or saved data changed.

## Baseline and authority

Authenticated GitHub reads and a public Git fetch confirmed development at
`f3b693dc1bddc9254dee89acfcf9a43157bd437d`, the merge of PR 70. Source tree:
`68b480499cc01f929ad36de7373c768c3d839d27`. No subsequent baseline delta was present.
Alembic reports exactly one head, `20261202_07`. The preparation branch is
`codex/agent-registry-pass2-handoff`, created from that verified head with a clean
working tree. The older planning branch and Dot's implementation checkout were
preserved.

[Specification v2.3](../architecture/agent-registry-identity.md), the
[roadmap](agent-registry-roadmap.md), Craig Architecture and current local contracts
remain authoritative. The Owner handoff is preserved without substantive edits;
only line endings and trailing whitespace are normalized. No specification change
or production implementation is included in this preparation.
Original handoff SHA256:
`6e7811a103c8624f99961cc488be34ab3f9a3595e9fafbe19a04f79e87a0031c`.

Dot must fetch/recheck development, inspect any delta, preserve existing work and
create `dot/agent-registry-pass2` or an equivalent new feature branch in its own
checkout. Review and import this documentation preparation commit. Produce one
coherent Dot-authored implementation PR targeting development. Push and open that
PR for Codex's independent review, then obtain Craig's acceptance and merge.
No approval of unpublished implementation is implied or required to open the PR.

## Existing code and integration boundaries

| Concern | Actual implementation and required extension |
| --- | --- |
| Native domain | `src.backend.domain.agent.Agent` remains frozen/slotted with `uid`, `name`, default empty description. Preserve that public import and constructor compatibility when adding lifecycle. `ProjectRole` remains domain-only; no ProjectRole persistence belongs here. Add Runtime, Machine and association concepts under domain without framework imports. |
| Repository composition | `infrastructure/database/sqlalchemy/session.py` owns `Database` and `RepositoryScope`. One worker-local Session supplies all repositories and `SessionTransactions`. Extend this graph and `infrastructure/database/models/__init__.py`; do not create another factory or transaction manager. |
| Owner Session | `OwnerSessionAuthority` validates the protected control/PG epoch and Session at fresh DB time. Metadata authentication uses read-only scopes. `OwnerSessionFence` supplies ordinary final-write authority; Registry consequential mutations require the stronger fresh-operation path. |
| Exact writes | `OwnerApi.admit_write()` creates a request-local `OwnerWriteFence` from a claimed fresh operation. `prepare_final()` reads control outside SQL; `require_final()` runs in the mutation transaction; `record_success()` completes and audits before commit. Registry writes must require this authority rather than expose an optional unauthenticated service path. |
| Route admission | `owner_api.is_fenced_write()` currently recognizes Project Save, GitHub grant start and account registration only. `write_arguments()` binds POST, canonical raw path, no query, exact body and operation UUID. `github_api.py` owns existing Origin/CSRF/body buffering. Extend the exact route contracts and bounded parsing together; a new route behind the middleware alone is insufficient. |
| Audit | The actual Protocol is `OwnerAuditStore`; its concrete adapter is `OwnerAuditRepository`. Extend `AuditEventKind` and `AuditTarget` for real Registry actions using the same append port/table/Session. Do not add a competing audit subsystem. |
| Native transport | `nativeTransport.ts` maps typed client calls to a finite IPC action set. Rust `owner_action.rs` enumerates actions and exact requests; `owner_broker.rs` performs target confirmation, fresh Hello, exact-byte submission and no replay. Extend all three and target-confirmation lookup for each Registry mutation. No arbitrary URL/path passthrough or browser HTTP fallback. |
| Owner UI | `OwnerGate` wraps the protected Workspace. `Workspace.tsx` has Projects/Agents/Settings and an empty Agents panel; `App.tsx` renders its placeholder. Add Registry navigation/views within Agents, including Machine management, while preserving accordion, focus, Project/account navigation and lock cleanup. |
| Verification | Reuse `tests/postgres_fixtures.py`, Owner tests, frontend injected transports and existing native/Linux runners. PostgreSQL fixtures generate disposable databases; actual role and competing-connection evidence remain mandatory. |

`OwnerFreshVerification.complete_in_scope()` records one terminal receipt outcome.
For a cascade, append the required child-record audit entries through the same
`OwnerAuditStore` and finish the operation receipt once. Calling
`OwnerWriteFence.record_success()` once per child would attempt to complete the
same one-use receipt repeatedly. Parent, children, association closures, receipt
completion and success events must commit or roll back together.

Existing `ProjectRegistrationService` illustrates final control refresh, an explicit
transaction, authority recheck, business write and success audit. Preserve its
existing business behavior; the Registry should not copy its test-oriented optional
fence into an ownerless public mutation path. New native business concepts belong
in domain even where earlier implementation placement is inconsistent.

## Lifecycle and concurrency review requirements

- Agent and Machine registration may directly create an active Registry record;
  pending registration needs an actual staged workflow. Runtime creation is always
  pending enrollment. Pass 2 offers no path to Runtime active/authenticated state.
- Specify and test the transition table. Agent reactivation cannot reactivate
  children. Agent retirement suspends eligible non-retired children without
  reviving already-retired Runtime records. Never erase historical facts on
  reactivation. An explicitly restored never-enrolled Runtime returns to pending
  enrollment. Respect the specification's Machine retirement semantics.
- Runtime suspension preserves its open Machine association; Runtime retirement
  closes it. Machine suspension preserves associations; Machine retirement closes
  them and leaves surviving Runtime identities unassociated. No automatic replacement.
- Creation/association must recheck current Agent, Runtime and Machine eligibility
  inside the final write scope. Define one consistent lifecycle/association lock
  order after the inherited installation/Session/grant locks, including multi-row
  cascades and concurrent registration. Review actual SQL and competing connections.
- Enforce one open association globally per Runtime with a partial unique index
  where the end timestamp is null. Close the old row before inserting the replacement;
  do not rely on unspecified ORM flush ordering. Rollback must restore the old open
  association if replacement or audit fails. Closed history is never reopened.
- Preserve native UUID FKs and independent association UID, constrained lifecycle
  values and history. Registry runtime-role grants permit required SELECT/INSERT/UPDATE,
  never DELETE/TRUNCATE/DDL. Do not change unrelated legacy-table grants.
- No new Agent/Machine name uniqueness policy is authorized. Registration concurrency
  tests must not invent automatic discovery or deduplication based on names/hosts.

## Baseline checks performed by Codex

Checked source: `f3b693dc1bddc9254dee89acfcf9a43157bd437d` on Windows.
Interpreter: Python 3.15.1, MSC 1951, AMD64. Existing isolated Codex venv was synced
to the merged development lock; no global environment or tracked dependency changed.

Versions: Pydantic 2.14.4, FastAPI 0.165.0, SQLAlchemy 2.1.9, Alembic 1.20.1,
Psycopg 3.3.9, WebAuthn 3.0.1, cryptography 50.0.2.

```powershell
.\.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest tests.test_domain tests.test_project_service tests.test_repo_account_service tests.test_owner_control tests.test_owner_api tests.test_owner_webauthn -v
```

The head was also inspected through `ScriptDirectory.from_config(Config('alembic.ini')).get_heads()`,
without database access. Both inspections returned the same single head. The test
subprocess removed inherited `LIGHTHOUSE_*` variables so no live configuration was
loaded. Result: 72 tests passed, zero failures/skips. `pip check` passed and the
single head was `20261202_07`. Tests used domain/service fakes, temporary control
files and signed synthetic WebAuthn material. No interactive Windows Hello ran.

These checks do not establish PostgreSQL concurrency, full Linux compatibility,
native UI acceptance, actual vault integration or independent Pass 1 security
approval. Dot must record the full Pass 2 matrix separately, including actual PG17
fresh/populated migration, runtime-role restrictions, competing connections, audit
failure rollback, restoration gating, frontend/native regressions and Linux 3.15.

## Inherited limits and implementation decisions

Pass 1's merge and Craig's explicit Pass 2 authorization permit this bounded next
increment. They do not establish Codex's outstanding independent Pass 1 security
review or turn its unexecuted checks into passed acceptance. Preserve the
[Pass 1 evidence](agent-registry-pass1-preflight.md), especially real desktop
lock/suspend/reboot, full process-kill coverage, elevated operator walkthrough,
coordinated PG/OpenBao restoration, external-vault and physical deployment limits.
Review inherited security code used by Registry operations as part of Pass 2's
independent review; any blocking defect must be addressed or escalated honestly.

Current backend bindings/contracts and README retain some pre-Pass-1 wording,
including dependency/table inventories and browser/native launch assumptions.
Reconcile affected actual-state documentation in the implementation; do not infer
permission to bypass Owner authentication from stale text. No material conflict
requiring Specification v2.3 changes was identified in this preliminary pass.

Pass 2 association/reassignment is a Registry history operation on unenrolled
Runtimes. It is not Pass 3's authenticated Machine migration/key activation.
Machine registered/active is not cryptographic trust, and Runtime pending enrollment
is not online or available. Do not create later-pass credential, presence, Session,
certificate, connector, ProjectRole or assignment placeholders.

Dot owns exact routes, minimal OS-metadata fields, cohesive class/module boundaries
and other routine choices within the handoff. Document the final choices and their
tests. No extra architectural approval gate is introduced by this preparation.

Live migrations, data resets, credentials, real Machine registration, PKI, vault,
production deployment and Caddy changes remain separately authorized. Stop when
the Pass 2 PR is ready for Craig's review; do not begin Pass 3.
