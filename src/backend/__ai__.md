# Backend Local Contract

## Last Verified (CI)

No CI workflow or result exists for the new implementation. This tree contains
architectural guidance and directory markers, not implemented functionality.

## Scope

`src/backend/` and its domain, services, and infrastructure subdirectories.
Frontend presentation and historical `_archive/` material are outside this scope.

## Purpose

Reserve clear responsibility boundaries for future approved backend work under
[Craig Architecture](../../docs/architecture/standards/README.md).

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

## Allowed Dependencies

No runtime dependencies are defined or installed by this footprint. Future
source dependencies must point inward. Domain rules must not import provider
SDKs, database/ORM types, transport models, frontend code, or archived code.
Application services must not depend on concrete infrastructure adapters.

## Public API / Key Exports

**Not yet defined.** No domain objects, services, interfaces, exports, API
endpoints, database schemas, or adapters are implemented.

## File Index

| Path | Reserved responsibility |
| --- | --- |
| `domain/` | Domain objects, invariants, and business rules. |
| `services/` | Application services and use-case coordination. |
| `services/api/` | API service boundary; exact interface not yet defined. |
| `infrastructure/database/` | Database infrastructure; ownership split not yet defined. |
| `infrastructure/adapters/codex/` | Future Codex integration. |
| `infrastructure/adapters/github/` | Future GitHub integration. |
| `infrastructure/adapters/sqlite/` | Future SQLite-specific adapter. |

## Known Gaps / Future-State Notes

Domain requirements, application behavior, runtime/tooling, public contracts,
API interface, configuration, and integrations are **not yet defined**. The
database/SQLite responsibility split awaits approved database requirements.

## Cross-Folder Contracts

The [frontend](../frontend/__ai__.md) owns presentation; no frontend/backend
communication contract is defined. [Development guidance](../../docs/development/__ai__.md)
records approved work and applicable verification. `config/` and `tests/` are
reserved for future approved configuration and tests, not current capabilities.

## Verification Contract

For this documentation/scaffolding scope, use the
[development verification guidance](../../docs/development/__ai__.md#verification-contract).
Application checks and their commands are **not yet defined**. Do not execute
archived code or its tests to verify this tree.
