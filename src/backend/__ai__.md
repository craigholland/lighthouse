# Backend Local Contract

## Last Verified (CI)

No CI workflow or result exists. Local domain and service verification is
described below; actual checked commits and results belong in the PR, not a
fabricated CI record.

## Scope

`src/backend/` and its domain, services, and infrastructure subdirectories.
Frontend presentation and historical `_archive/` material are outside this scope.

## Purpose

Own the pure domain data types and permission definitions, Project input/output
models, and Project CRUD under
[Craig Architecture](../../docs/architecture/standards/README.md). The service
owns its storage Protocol; concrete infrastructure remains reserved.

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
- Translate explicitly between Pydantic representations and immutable domain
  Projects. `ProjectService` receives its repository through its constructor;
  the repository stores and returns domain objects only.
- Current Project input fields are all required. Updates replace all three
  descriptive fields using `dataclasses.replace()` and preserve the UUID.
  Future sentinel/null/value distinctions do not introduce partial updates
  or sentinel handling into these models or this service.

## Allowed Dependencies

Python 3.15 or newer is required by the root
[`pyproject.toml`](../../pyproject.toml). Pydantic 2.14.4 is the only direct
third-party runtime dependency and is confined to service representations and
their validation. Domain code still uses only the Python standard library:
`dataclasses`, `uuid`, `enum`, and `typing`.
Domain rules must not import provider SDKs, database/ORM types, transport models,
services, frontend code, or archived code. Application services must not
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
- `ProjectCreate`: frozen Pydantic input with required strict-string `name`,
  `description`, and `github_repository`; extra fields and nulls are rejected.
  Name and repository are trimmed; name must be nonblank and repository must
  have nonempty owner/repository components without whitespace. Description may
  be empty and is preserved verbatim. No repository existence check is made.
- `ProjectModel`: extends that input with a required UUID `id` and attribute-based
  validation of the domain Project; frozen behavior and extra-field rejection
  are inherited.
- `ProjectRepository`: narrow Protocol defining `add`, `get`, `list`, `save`,
  and `delete` using domain Projects and UUIDs.
- `ProjectService`: `create(ProjectCreate)` or keyword-only complete fields,
  `get(UUID)`, `list()`, `update(UUID, ProjectCreate)`, and `delete(UUID)`.
  Field-based creation builds a ProjectCreate and delegates to the canonical
  model path, which generates a UUID once and adds one domain object. Get
  returns None when absent; list returns a tuple in repository order. Update
  and delete raise the local `ProjectNotFoundError` when absent. Successful
  create, get, and update return ProjectModel; successful delete returns None.

APIs, concrete persistence, registries, permission enforcement, and additional
domain behavior are **not yet defined**.

## File Index

| Path | Responsibility |
| --- | --- |
| `domain/project.py` | Immutable project data. |
| `domain/project_role.py` | Immutable project role data and declared permissions. |
| `domain/agent.py` | Immutable global agent data. |
| `domain/permissions/_base.py` | Shared string-enum metadata construction. |
| `domain/permissions/message.py` | The three approved message permission definitions. |
| `domain/permissions/__init__.py` | Public `Permission` and `Message` exports. |
| `services/models/project.py` | Validated frozen Project input/output representations. |
| `services/project_repository.py` | Storage Protocol owned by ProjectService. |
| `services/project_service.py` | Project CRUD coordination and ProjectNotFoundError. |
| `services/api/` | API service boundary; exact interface not yet defined. |
| `infrastructure/database/` | Database infrastructure; ownership split not yet defined. |
| `infrastructure/adapters/codex/` | Future Codex integration. |
| `infrastructure/adapters/github/` | Future GitHub integration. |
| `infrastructure/adapters/sqlite/` | Future SQLite-specific adapter. |

## Known Gaps / Future-State Notes

Domain requirements beyond these data types and permission definitions are
**not yet defined**. No RoleAssignment or Message entity, messaging behavior,
other service, registry, enforcement system, concrete persistence, or adapter
exists. API, configuration, integrations, build tooling, and the database/SQLite
responsibility split await separately approved requirements.

## Cross-Folder Contracts

The [frontend](../frontend/__ai__.md) owns presentation; no frontend/backend
communication contract is defined. [Development guidance](../../docs/development/__ai__.md)
records approved work and applicable verification. `config/` remains reserved.
[`tests/test_domain.py`](../../tests/test_domain.py) exercises the pure domain
foundation. [`tests/test_project_service.py`](../../tests/test_project_service.py)
exercises the real service through the Protocol using a dictionary-backed
test-only repository. No concrete production repository is selected.

## Verification Contract

Set up the isolated Python 3.15+ environment using the
[development verification guidance](../../docs/development/__ai__.md#verification-contract),
then run from the repository root without installing a test framework:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```

The tests import the requested source tree as namespace packages from the
repository root; no package installation or `PYTHONPATH` override is required.
They cover construction, frozen/slotted behavior, defaults, permission
collections, string values, descriptions, and membership, plus Pydantic
validation, both create signatures and canonical delegation, domain translation,
UUID generation/preservation, CRUD, and missing-project behavior. Service tests
prove behavior against a test-owned repository, not live persistence or an API.
Use the development contract for metadata, dependency, documentation, and Git
checks. Do not execute archived code or its tests to verify this tree.
