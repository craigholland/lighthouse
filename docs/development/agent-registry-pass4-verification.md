# Agent Registry Pass 4 verification

## Authorization and starting point

Craig explicitly released G1 in [Issue #75](https://github.com/craigholland/lighthouse/issues/75)
at the final design commit `5efcc2191f69f788c45ad8a07d83be0587b2095a`.
That release supersedes only the preparation-stage G1 status in the immutable
[handoff](agent-registry-pass4-handoff.md). All nine design decisions remain binding.
G2 actual-Agent acceptance and G3 production activation are pending; neither is
released. Private Windows Hello/UAC actions are separately gated.

Re-fetched `development` at `e5688cd7941134833ac6102fa8d2d4ab15c07ac4`,
with its source tree matching the independently reviewed Pass 3 head
`60deb39c14f7ef734ffdc0b7330f9c10bbf3c872`. The only Alembic head before
implementation was `20261202_09` (11 revisions). The isolated branch
`dot/agent-registry-pass4` retains all five approved design commits unchanged:
`9542ec1`, `7b7f7f8`, `1681d40`, `60d038d`, and `5efcc21`.
The design diff touches seven documentation paths; the archive tree is unchanged.

## Local checkpoint

This checkpoint is not the integrated acceptance matrix. The initial work
introduces native binding and presence values, narrow storage contracts, and
the typed issuance fingerprint. It has not yet wired these capabilities into
the Runtime API or production composition.

| Check | Command / environment | Result |
| --- | --- | --- |
| Development and approved design ancestry | Git 2.52.0.windows.1: `git merge-base origin/development origin/pr-76-g1` and `git log --reverse --oneline origin/development..HEAD` | Exact baseline and the five reviewed commits. |
| Documentation diff | `git diff --check origin/development...origin/pr-76-g1` | Passed. |
| Migration topology | Python 3.15.1 / Alembic 1.20.1: `build/dot-pass4-venv/Scripts/python.exe -m alembic heads` | One head, `20261202_09`; command connects to no database. |
| Native values and typed issuance | Python 3.15.1 / Pydantic 2.14.4: `build/dot-pass4-venv/Scripts/python.exe -W error::ResourceWarning -m unittest tests.test_runtime_pass4_foundation -v` | Five tests passed. |
| G1 integrated acceptance | See the [handoff](agent-registry-pass4-handoff.md). | Pending. |
| G2 and G3 | Actual Agent context/model and production activation. | Pending, not authorized or run. |

The existing checkout `.venv` ran Python 3.14.2 and lacked Alembic; it was
not reused or changed. A separate ignored Python 3.15.1 environment was
prepared with `-m pip install --disable-pip-version-check -r requirements-dev.lock`.
The Windows Docker CLI could not reach Docker Desktop's engine; the
`Ubuntu-KEVEN` WSL registration pointed to a missing VHDX.
The prior disposable environment in `Ubuntu-22.04` still exposes the isolated
verification images. No host configuration was changed to work around these failures.

## PostgreSQL foundation checkpoint

- On the pre-migration checkpoint `b69e6af0fdf4a44fb295602ae5d8b77d5044ab58`,
  the full disposable suite found 353 tests: 344 passed and nine external
  OpenBao checks were skipped. The WSL `Ubuntu-22.04` fixture used Python
  3.15.1 and PostgreSQL 17.12 (Debian 17.12-1.pgdg12+1), with no published PG
  port and no production inputs.
- Appended `20261202_10` after `20261202_09`. The populated backfill preserves
  the original Session row, original expiration, fence and available hash.
  It does not attach a legacy Session to an integration. The runtime-role
  closure check verifies same-transaction current-verifier redaction and
  preservation of the separate original recovery verifier.
- Two focused populated-backfill and closure tests passed. An initial full
  regression with the new migration found 355 tests: 345 passed, nine
  skipped, one failed. The exact-schema expectation still listed only the
  original tables. The corrected inventory retains the UUID/default checks
  and Alembic metadata comparison and lists exactly the two new tables.
- Two focused schema/Owner tests passed after correction. The Owner test
  uses a synthetic exact-body WebAuthn claim and real PostgreSQL, with no
  interactive Windows Hello. It checks atomic audit and stale-revision
  denial. It does not mount an application or native action.
- Full rerun: 356 tests, 347 passed, nine external OpenBao skips. Each
  PostgreSQL fixture verified the disposable container and internal
  network were absent after cleanup.

Linux command: from the isolated checkout via `wsl -d Ubuntu-22.04 -- python3`,
run the named disposable `pg-suite.py` harness with its pinned Linux
dependency overlay and no unittest selectors (invokes
`python -W error::ResourceWarning -m unittest discover -s tests`). Each test
uses its own generated database; the runtime integration tests use a
restricted fixture role. No connecting to a running Lighthouse database.

The binding service is not yet mounted. In particular, a bound Session's
signed integration echo, current-lease consumers, and full expiry and
restoration redaction remain to be assembled before G1 acceptance.

## Protected client start

Focused command on Windows: `build/dot-pass4-venv/Scripts/python.exe
-W error::ResourceWarning -m unittest tests.test_runtime_request_preparation -v`.
Two checks passed using an ephemeral P-256 software fixture and the existing
RFC 9421 verifier: exact unchanged body and origin, redacted request
representation, correct proof verification and local rejection of unapproved
targets or missing Session secret. This is not CNG, Schannel, DPAPI, helper,
journal or assembled Runtime-client acceptance.
