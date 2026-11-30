# Development Documentation Local Contract

## Last Verified (CI)

No CI workflow or result exists for the new implementation. Documentation and
directory scaffolding do not establish running application capabilities.

## Scope

`docs/development/`: new Lighthouse development guidance, approved decisions,
and implementation documentation. `_archive/` is historical and outside this
contract's authority.

## Purpose

Keep current development guidance grounded in approved requirements and the
[Craig Architecture standards](../architecture/standards/README.md).

## Architectural Rules

Distinguish an approved requirement, a provisional folder boundary, a proposal,
and implemented behavior. Record verification only for actual checks and their
identified state. Guidance must preserve inward dependency direction, explicit
contract ownership, and Craig's scope/merge authority. Do not carry forward
archived Lighthouse decisions as new requirements or create an implementation
backlog without an authorized assignment.

## Allowed Dependencies

Link to the active standards, approved task sources, root guidance, and relevant
local contracts. Historical references grant no implementation authority. This
documentation depends on no application runtime or toolchain.

## Public API / Key Exports

Application APIs, messaging protocols, and integrated runtime verification are
**not yet defined**. The backend contract owns the domain data types, permission
definitions, Project models/service/storage Protocol, Project-only SQLite schema
and persistence, and focused checks. The root pyproject.toml owns the minimum
Python version and sole direct runtime dependency.

## File Index

- `__ai__.md`: development-documentation ownership and current verification scope.
- [Root README](../../README.md): project identity and source organization.
- [Root instructions](../../AGENTS.md): contributor authority and orientation.
- [Project metadata](../../pyproject.toml): Python 3.15 minimum and Pydantic pin.

## Known Gaps / Future-State Notes

Requirements beyond the domain foundation and bounded Project SQLite CRUD are
**not yet defined**. The API boundary, further persistence, provider integrations,
application startup, configuration formats, and production verification await
later approved work.

## Cross-Folder Contracts

[Backend](../../src/backend/__ai__.md) and [frontend](../../src/frontend/__ai__.md)
contracts govern their own provisional source boundaries. The
[standards index](../architecture/standards/README.md) identifies the adopted
standards and the sole project-specific link adaptation.

## Verification Contract

For documentation/scaffolding changes, run from the repository root:

```powershell
git diff --check
git diff --cached --check
```

For a committed task PR, also run:

```powershell
git diff --check origin/development...HEAD
```

Python **3.15 or newer** is the permanent Owner-approved minimum unless Craig
explicitly revises it. Run all commands from the repository root. Create a local
environment with an actual supported interpreter; if one is unavailable, report
that prerequisite rather than testing with an older Python or changing global
software. With the Windows Python launcher:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --index-url https://pypi.org/simple "pydantic==2.14.4"
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "import sys, pydantic; print(sys.version); print(pydantic.__version__); assert sys.version_info >= (3, 15)"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -c "import tomllib; from pathlib import Path; p = tomllib.loads(Path('pyproject.toml').read_text())['project']; assert p['requires-python'] == '>=3.15'; assert p['dependencies'] == ['pydantic==2.14.4']; print(p)"
```

Pydantic 2.14.4 is the only direct third-party runtime dependency. Its
[2.14 release line explicitly supports Python 3.15](https://pydantic.dev/docs/validation/latest/get-started/changelog/#v2140-2026-10-08);
the [pinned release metadata](https://pypi.org/project/pydantic/2.14.4/) and actual
installation/tests establish the selected interpreter combination. Required
transitive dependencies come from Pydantic; no optional extras are requested.
Do not install the project with an implicit build backend or add packaging
infrastructure just to run these namespace-package tests.

The suite preserves pure domain and mocked Project CRUD checks and adds real
SQLite integration checks through the existing ProjectService with ProjectDB
and SQLiteAdapter. SQLite is provided by the Python standard library; no new
runtime dependency is required. Integration tests use `:memory:` or temporary
file-backed databases, close their connections explicitly, and leave no database
artifacts in the repository. They cover CRUD, UUID mapping, reopening files,
duplicate rejection, write and commit failures, rollback, and connection cleanup.
They do not establish an API, application runtime, or production configuration.

For focused SQLite verification and the exact linked SQLite version:

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -p "test_sqlite_project_repository.py" -v
.\.venv\Scripts\python.exe -c "import sqlite3; print(sqlite3.sqlite_version)"
```

Record the exact Python, Pydantic, and linked SQLite versions, commands, test
counts, failures, and checked commit in the PR. Older-interpreter results do not
satisfy this contract. No test framework, dependency manager, linter, type checker, build
system, or CI system is configured by this increment.

Check internal links in active Markdown documents, requested tracked directory
paths, standards against their pinned sources and documented adaptations, and
archive-tree identity against the task baseline. Confirm a clean working tree
after commit. These are documentation/preservation checks, not application tests
or CI evidence. Further application commands, dependencies, and their scope are
**not yet defined**; do not install unrelated tooling or execute archived code
to fill that gap.
