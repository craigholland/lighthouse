# Frontend Local Contract

## Last Verified (CI)

No CI workflow or result exists for the new implementation. This folder contains
guidance only; no frontend functionality is implemented.

## Scope

`src/frontend/`. Backend responsibilities and historical `_archive/` material
are outside this scope.

## Purpose

Own user interface and presentation for future approved Lighthouse work under
[Craig Architecture](../../docs/architecture/standards/README.md).

## Architectural Rules

Keep presentation separate from stable domain rules and application use-case
coordination. Consume approved application contracts when those exist; do not
invent them here. Translate presentation inputs and outputs at the boundary.
The folder's existence selects no framework, component model, or build system.

## Allowed Dependencies

No frontend runtime or dependencies are defined. Presentation must not become
the owner of domain policy or directly depend on database internals, provider
SDKs, private backend implementation details, credentials, or archived code.

## Public API / Key Exports

**Not yet defined.** No components, routes, exports, or backend client exist.

## File Index

- `__ai__.md`: governs this future presentation boundary.
- No implementation files or frontend tooling are present.

## Known Gaps / Future-State Notes

UI requirements, framework/runtime, delivery/build setup, backend communication,
and application verification are **not yet defined** and await approval.

## Cross-Folder Contracts

The [backend contract](../backend/__ai__.md) owns domain, application-service,
and infrastructure boundaries. Their communication interface is not yet defined.
[Development guidance](../../docs/development/__ai__.md) records approved scope
and applicable verification; it does not authorize unapproved UI behavior.

## Verification Contract

Use the [development verification guidance](../../docs/development/__ai__.md#verification-contract)
for this documentation-only folder. Frontend build and application test commands
are **not yet defined**. Do not install tooling or run archived UI code for this
scaffolding task.
