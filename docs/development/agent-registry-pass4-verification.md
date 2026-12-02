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
