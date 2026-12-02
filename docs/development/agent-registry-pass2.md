# Agent Registry Pass 2

Implementation for [Issue #71](https://github.com/craigholland/lighthouse/issues/71)
against development `f3b693dc1bddc9254dee89acfcf9a43157bd437d`. The
[Owner handoff](agent-registry-pass2-handoff.md) was imported unchanged at
`2fd6db76137eb1f008cea93e7d684956d4abedc1`. The
[identity specification](../architecture/agent-registry-identity.md) is unchanged.

## Behavior and authority

- Agent and Machine registration creates an active Registry identity, not
  an operational endpoint. All four entities use independent application-created
  native UUIDs; a Runtime always has exactly one permanent Agent parent.
- Agent suspension/retirement suspends eligible non-retired children. An explicit
  Agent reactivation, including retirement reversal, does not reactivate children.
  An explicitly reactivated suspended Runtime returns only to pending enrollment,
  with an eligible parent. There is no enrollment or activation route. Runtime
  retirement is terminal and closes the current association without deleting any
  history. Machine suspension retains open associations; reactivation is available
  from suspension only. Machine retirement is terminal and closes all current
  intervals without deleting or reassigning Runtimes. Machine registration and
  retirement are recorded as UTC database-clock timestamps; the latter is paired
  atomically with retirement status and closes all that Machine's open intervals.
- Reassignment identifies the exact previous open interval and destination by UID.
  One open interval is reserved per Runtime, including during suspension.
  PostgreSQL enforces the partial unique index and restricts history updates to
  one closure. Reassignment closes before inserting; rollback preserves the old
  open interval. A Machine can host multiple Runtimes. Both Runtime and Machine
  views retain closed intervals; Machine details identify currently associated
  Runtimes without implying that they are connected or trusted.
- Within the normal request-owned Session, final writes acquire the inherited
  installation/Owner Session/grant fencing locks before a transaction-scoped
  Registry advisory lock. All Registry writes take that lock before row locks,
  and cascades take their child rows in UUID order. This serializes these
  infrequent Owner operations and puts eligibility reads after any competing
  completed lifecycle mutation. Storage uniqueness remains the last safeguard.
  There is no network I/O in this transaction. Registry business state, child
  audit entries and one terminal operation receipt commit together; confirmed
  failure is separately accounted for after rollback. No automatic request replay.

## Registry service boundary

Registry creation, reads, lifecycle and association operations accept validated
service models, including native UUID targets and explicit lifecycle actions.
They return frozen views (or tuples of views for inventories and history).
Domain and repository values remain native; HTTP only binds the path and exact
request body and serializes the resulting views. Mutation output is validated
inside the same transaction, before the successful receipt. If output validation
fails, the mutation and its child audit roll back together. The inherited failure
receipt is recorded separately and the same request cannot replay.

## Owner API

All paths below are under `/api`. UUID path/body values are canonical nonzero
lowercase text. Responses are no-store and do not expose credential sources.

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/agents`, `/agents/{uid}` | Global Agent list or one Agent |
| GET | `/agents/{uid}/runtimes`, `/runtimes/{uid}` | Runtime inventory or one Runtime |
| GET | `/machines`, `/machines/{uid}` | Machine metadata with registration/retirement instants |
| GET | `/runtimes/{uid}/machine-associations` | Current and closed intervals |
| GET | `/machines/{uid}/machine-associations` | Intervals and their associated Runtime metadata |
| POST | `/agents`, `/agents/{uid}/runtimes` | `name`, optional `description` |
| POST | `/machines` | `name`, optional `description` and `operating_system` |
| POST | `/agents/{uid}/suspend`, `/agents/{uid}/reactivate`, `/agents/{uid}/retire` | Empty JSON object |
| POST | `/runtimes/{uid}/suspend`, `/runtimes/{uid}/reactivate`, `/runtimes/{uid}/retire` | Empty JSON object |
| POST | `/machines/{uid}/suspend`, `/machines/{uid}/reactivate`, `/machines/{uid}/retire` | Empty JSON object |
| POST | `/runtimes/{uid}/machine-associations` | Exact `machine_uid` and absent/null `expected_uid` for initial association; exact prior UID for reassignment |
| POST | `/runtimes/{uid}/machine-associations/close` | Exact prior `expected_uid` |

Reads revalidate the recovery gate and Owner Session inside a read-only scope
without extending idle time. POSTs require trusted Origin, existing session
CSRF, bounded JSON, native target confirmation and a fresh one-use Owner grant
binding the canonical method, path and raw request bytes. The native side
looks up existing targets via authenticated reads and never accepts a caller URL
or provides a browser fallback. Future enrollment, authentication credentials,
presence, Machine trust, role assignments, messaging and dispatch are out of scope.

## Database and review

Alembic `20261202_08` appends to `20261202_07`. The four tables are `agents`,
`agent_runtimes`, `machines`, and `runtime_machine_associations`. The non-superuser
`lighthouse_runtime` gets SELECT/INSERT and only lifecycle or closure columns for
UPDATE; it cannot modify UUIDs/FKs, DELETE, TRUNCATE, or apply DDL. Downgrade refuses
nonempty Registry tables rather than destroy recorded history.

The [Pass 1 evidence and limitations](agent-registry-pass1-preflight.md)
remain in force. This is a code review candidate, not independent security
approval or operational acceptance. No live migration, deployment, credentials,
Windows Hello, host lifecycle restart, physical-client acceptance or combined
PostgreSQL/OpenBao restore ran for Pass 2.

### Review evidence on KEVEN

- Ubuntu 22.04 WSL, Python 3.15.1 / PostgreSQL 17.12: `python -m pip check`
  and `python -W error::ResourceWarning -m unittest discover -s tests` in an
  internal disposable PostgreSQL fixture. Recorded 285 passed and nine skipped
  because an external disposable TLS OpenBao vault was not configured.
  Registry API cases used the real non-superuser `lighthouse_runtime` grant set,
  fresh signed synthetic ES256 proofs and temporary Owner control files.
- The fixture upgraded populated Pass 1 rows unchanged and checked the exact
  schema/ORM inventory and native UUID constraints on a fresh DB. Competing
  connections exercised registration, association, reassignment and retirement.
  Forced INSERT and audit failures retained the old open interval; audited
  cascades rolled back together, and separate Owner revocation after grant claim
  prevented a later Registry write. Machine registration/retirement timestamps and
  both directions of association history were verified through the API.
- Real PostgreSQL custom-format backup/restore into a separate test database
  preserved all four Registry entities. First request and a fresh API/pool
  start remained held pending reconciliation. Synthetic signed recovery recovered
  Owner access to historical Registry records but did not enroll or activate a
  Runtime. This is not a Windows/WSL restart or a combined vault restore.
- Windows Node 24.13.0: `npm --prefix src/frontend run build` and
  `npm --prefix src/frontend test` passed (165 tests). The Registry tests used
  injected transport data, not an installed or deployed app.
- Windows Cargo 1.93.0: `cargo fmt --check`, locked/offline
  `cargo test --all-targets --features owner-operator,tauri/custom-protocol` and
  `cargo check --release` with the same target/features selection passed
  (17 desktop and 12 operator tests). No real Hello prompt was requested by Pass 2.
- Git whitespace and 134 changed-document relative paths (not fragments) passed;
  the specification and historical archive are unchanged.


### PR #72 review follow-up

- Disposable PostgreSQL 17.12 and Python 3.15.1: 295 tests passed, nine
  external TLS OpenBao checks skipped, and dependency integrity passed.
  Standalone tests cover all three new native values and the public Registry
  service without HTTP. The real PostgreSQL regression demonstrates that an
  invalid service output rolls back retirement, its association closure and
  child audit, records failure, and cannot replay the consumed grant.
- The new production Python callable docstrings and this document's local
  links were checked. Frontend, native, schema and deployment behavior were
  not changed in this follow-up.
