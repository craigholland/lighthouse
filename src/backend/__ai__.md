# Backend Local Contract

## Last Verified (CI)

No CI workflow or result exists. Local domain verification is described below;
actual checked commits and results belong in the PR, not a fabricated CI record.

## Scope

`src/backend/` and its domain, services, and infrastructure subdirectories.
Frontend presentation and historical `_archive/` material are outside this scope.

## Purpose

Own the initial pure domain data types and permission definitions under
[Craig Architecture](../../docs/architecture/standards/README.md). Application
services and infrastructure remain reserved for future approved work.

## Architectural Rules

- Stable domain objects, invariants, and business rules belong in `domain/`.
  Domain rules must remain independent of services, infrastructure, databases,
  providers, API transports, and presentation technologies.
- Application services coordinate use cases and use explicitly owned contracts
  defined with their inner consumers. Concrete adapters implement those contracts
  and translate external representations at the infrastructure boundary.
- Keep framework-specific wiring and operational details at outer boundaries.
  The reserved `services/api/` path does not select a transport, framework,
  endpoint, or process model.
- `infrastructure/database/` and `infrastructure/adapters/sqlite/` are reserved
  locations. Their division of responsibilities is not yet defined; do not
  introduce duplicate persistence abstractions to populate them.
- Empty directories authorize no implementation. Contracts and functionality
  require separately approved requirements before they are defined.
- `Agent` identity is global and contains no project or role reference.
  `ProjectRole` references its project by UUID and declares immutable typed
  responsibilities and permission collections. These are data definitions,
  without runtime coercion, speculative validation, or permission enforcement.

## Allowed Dependencies

Current domain code uses only the Python standard library: `dataclasses`,
`uuid`, `enum`, and `typing`. No third-party runtime dependency is introduced.
Domain rules must not import provider SDKs, database/ORM types, transport models,
services, frontend code, or archived code. Future application services must not
depend on concrete infrastructure adapters.

## Public API / Key Exports

- `Project`: frozen, slotted dataclass with UUID `id`, `name`, `description`,
  and `github_repository`.
- `ProjectRole`: frozen, slotted dataclass with UUID `id` and `project_id`,
  `name`, `description`, `responsibilities: tuple[str, ...] = ()`, and
  `permissions: frozenset[Permission] = frozenset()`.
- `Agent`: frozen, slotted dataclass with UUID `id`, `name`, and
  `description: str = ""`; independent of projects and roles.
- `permissions.Permission`: memberless `StrEnum` base whose custom `__new__`
  associates a canonical string value and descriptive metadata.
- `permissions.Message`: only `send`, `read`, and `acknowledge`, with canonical
  values `message.send`, `message.read`, and `message.acknowledge` and their
  human-readable descriptions. This is a permission enum, not a Message entity.

Services, interfaces, APIs, persistence, registries, permission enforcement,
and additional domain behavior are **not yet defined**.

## File Index

| Path | Reserved responsibility |
| --- | --- |
| `domain/project.py` | Immutable project data. |
| `domain/project_role.py` | Immutable project role data and declared permissions. |
| `domain/agent.py` | Immutable global agent data. |
| `domain/permissions/_base.py` | Shared string-enum metadata construction. |
| `domain/permissions/message.py` | The three approved message permission definitions. |
| `domain/permissions/__init__.py` | Public `Permission` and `Message` exports. |
| `services/` | Application services and use-case coordination. |
| `services/api/` | API service boundary; exact interface not yet defined. |
| `infrastructure/database/` | Database infrastructure; ownership split not yet defined. |
| `infrastructure/adapters/codex/` | Future Codex integration. |
| `infrastructure/adapters/github/` | Future GitHub integration. |
| `infrastructure/adapters/sqlite/` | Future SQLite-specific adapter. |

## Known Gaps / Future-State Notes

Domain requirements beyond these data types and permission definitions are
**not yet defined**. No RoleAssignment or Message entity, messaging behavior,
service, registry, enforcement system, persistence, or adapter exists. API,
configuration, integrations, packaging, and the database/SQLite responsibility
split await separately approved requirements.

## Cross-Folder Contracts

The [frontend](../frontend/__ai__.md) owns presentation; no frontend/backend
communication contract is defined. [Development guidance](../../docs/development/__ai__.md)
records approved work and applicable verification. `config/` remains reserved.
[`tests/test_domain.py`](../../tests/test_domain.py) exercises only the current
pure domain foundation, without infrastructure, services, or archived code.

## Verification Contract

Run from the repository root with an available Python interpreter supporting
`StrEnum`, using the standard library without installing a test framework:

```powershell
python -m unittest discover -s tests -p "test_domain.py" -v
```

The tests import the requested source tree as namespace packages from the
repository root; no package installation or `PYTHONPATH` override is required.
They cover construction, frozen/slotted behavior, defaults, permission
collections, string values, descriptions, and membership. For documentation and
Git checks, use the [development verification guidance](../../docs/development/__ai__.md#verification-contract).
Application integration checks are **not yet defined**. Do not execute archived
code or its tests to verify this tree.
