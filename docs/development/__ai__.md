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

Application APIs, messaging protocols, schemas, and integrated application
verification are **not yet defined**. The backend contract owns the current
domain data types, permission definitions, and focused checks.

## File Index

- `__ai__.md`: development-documentation ownership and current verification scope.
- [Root README](../../README.md): project identity and source organization.
- [Root instructions](../../AGENTS.md): contributor authority and orientation.

## Known Gaps / Future-State Notes

Requirements beyond the initial domain foundation are **not yet defined**.
The API boundary, database/SQLite ownership split, integrations, runtime,
configuration formats, and application verification await later approved work.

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

For the initial domain data types and permission definitions, use the existing
Python interpreter and standard-library test runner from the repository root:

```powershell
python -m unittest discover -s tests -p "test_domain.py" -v
```

This checks pure domain construction and invariants, not application integration
or live infrastructure. No test framework installation is required.

Check internal links in active Markdown documents, requested tracked directory
paths, standards against their pinned sources and documented adaptations, and
archive-tree identity against the task baseline. Confirm a clean working tree
after commit. These are documentation/preservation checks, not application tests
or CI evidence. Future application commands, dependencies, and their scope are
**not yet defined**; do not install a toolchain or execute archived code to fill
that gap.
