---
title: "Craig Architecture Python Guidance"
created_date: 2026-11-21
update_date: 2026-11-30
status: APPROVED
tags: [python, src-layout, domain-types, protocols, dependency-injection, testing, module-cohesion]
---

# Craig Architecture Python Guidance

This supplement applies [Craig Architecture](Craig-Architecture.md) to Python. Project-specific runtime versions and packaging remain with the active project configuration and implementation task.

## Package and Repository Structure

For a new independently packaged application, prefer an installable `src/<package>/` layout with tests outside the production package. Existing project bindings determine the actual namespace and layout. These standards do not require restructuring a working namespace, installing the project or adding `PYTHONPATH` workarounds. Keep repository-level documentation, CI, and scripts separate from runtime modules.

Organize code by responsibility and domain concern. Layer packages such as `domain`, `services`, `ports`, and outer adapters are useful when they express actual boundaries; an empty package hierarchy is not a prerequisite for a prototype.

Each independently packaged application or library owns its dependencies and build configuration. Shared code should have an explicit package boundary when justified. Avoid cross-application private imports and ad hoc `PYTHONPATH` wiring.

## Types and Boundary Translation

Reusable native Python application types must reside in the domain layer. This includes application dataclasses, entities, value objects and enumerations independent of concrete frameworks, persistence and transport. Group them into logically cohesive modules and subpackages by responsibility and subject matter; do not create one undifferentiated types module. Use typed, focused contracts with system vocabulary.

Pydantic service models represent and validate application inputs/outputs. ORM records, raw provider payloads and infrastructure-specific structures without independent application meaning belong at their respective boundaries. Map external records into domain-owned types before using them for core reasoning. A native class used across an application boundary is not infrastructure-owned merely because its subject concerns a provider.

Types representing exclusively private execution state may remain with their owning implementation when this preserves cohesion without duplicating an application concept. This exception follows semantic ownership, not the presence or absence of `@dataclass`. It does not permit reusable application types to remain with orchestration or exempt application-defined exceptions and Protocols from their dedicated ownership rules.

## Ports and Public Surfaces

Prefer `typing.Protocol` for narrow capability contracts. Use an abstract base class when shared behavior or nominal semantics provides concrete value. Runtime protocol inspection should be introduced only when required.

All application-defined `typing.Protocol` classes must be consolidated in an application-owned contracts area, organized into cohesive modules by responsibility and subject matter. The consuming application layer owns each contract; infrastructure implementations satisfy it. Services depend on these contracts, and the outer composition boundary chooses implementations. The project binding specifies the directory without prescribing it for other projects.

Keep interfaces focused on capabilities the consumer actually needs. Document behavioral expectations, arguments, results, failure semantics and guarantees on Protocol classes and methods. Method signatures alone are insufficient. Consolidation does not authorize additional Protocols, generic repositories or speculative abstraction layers.

Use thin, side-effect-free `__init__.py` files for curated public exports. Internal modules can import intended sibling modules directly using absolute paths; routing every internal import through package exports often creates circular dependencies. Import style does not authorize reaching across private implementation boundaries.

## Wiring and Import Safety

Supply dependencies through constructors or function parameters and compose implementations at entry points, bootstrap functions, or test setup. Keep framework-specific dependency mechanisms outside domain and service code.

Use absolute imports throughout active Python production code and tests. Leading-dot relative imports are prohibited, including within packages and export modules. Use the namespace defined by the project binding. This makes dependencies visible for review, discovery, relocation and automated analysis without requiring namespace changes or packaging/path workarounds.

Imports should not establish network connections, open a live database, start an application, or construct provider clients as incidental side effects.

Treat circular imports as a structural warning. Consider moving a shared concept inward, extracting a contract, or splitting responsibility. Type-only imports and postponed annotations can solve genuine typing concerns; local imports must not conceal reversed dependencies.

## Transactions and Session Lifetime

Services consume a narrow application-owned Protocol for transaction boundaries,
without importing ORM Sessions or Connections. The outer composition boundary
explicitly supplies the same transaction implementation and session-bound
repositories for a request/workflow. Infrastructure creates, commits, rolls back
and closes those resources on their owning worker; do not share mutable Sessions
across threads or obtain them through hidden global/context-local lookup.

Account deliberately for ORM autobegin. Finish short preliminary read scopes
before HTTP, vault or other external work, then revalidate within a fresh mutation
scope. Document nested-scope behavior, rollback after caught inner failures,
readonly enforcement and uncertain commit acknowledgement. Repositories never
commit a service's shared operation independently. Integration tests should prove
atomicity, cleanup, concurrency and external-I/O separation with the actual
selected database; mocks alone cannot establish these guarantees.

## State and Error Behavior

Persistent native record identities use `uid: uuid.UUID`, with foreign keys named
`<entity>_uid` and native UUID values. Generate each new record's independent UUID
through application-owned `uuid7()` creation; retain it through ordinary updates
and association metadata replacement. The [Record Identity Standard](Craig-Architecture.md#record-identity-standard)
applies equally to entities and one-to-one/association records. Preserve existing
UUID values during naming migrations. External IDs keep their native semantic
types; temporary observations and credential references do not acquire record
UUIDs merely because their representations carry identifiers. Project bindings
own concrete database representation and upgrade policy.

Express state transitions, allowed operations, failure outcomes, and units clearly. Keep source state distinct from cached observations or persisted representations. Define deterministic ordering, rounding, time inputs, and random-state ownership where reproducibility requires them.

Use explicit results or exceptions appropriate to the layer. Translate provider and persistence failures at their boundaries rather than exposing SDK-specific errors as core vocabulary.

All application-defined exception classes must live in a centralized domain-owned errors area, grouped into cohesive modules or subpackages by application concept and responsibility. Use meaningful descriptive names and document when each exception is raised. They must remain independent of concrete infrastructure and framework dependencies and provide consistent failure vocabulary across boundaries. Native Python, framework and third-party exceptions may originate in their appropriate layers. Do not introduce unnecessary exception inheritance or generic exception frameworks.

## Docstring Contract

Meaningful docstrings are required throughout active Python production code. Use a consistent Google-style convention: a concise purpose statement, enough context to explain responsibility and constraints, and `Args:`, `Returns:`, `Yields:`, `Raises:` or `Attributes:` sections when relevant. Describe side effects and behavioral guarantees explicitly where they matter. Omit irrelevant sections; do not repeat annotations, obvious syntax or the method name as documentation.

| Element | Required meaning |
| --- | --- |
| Modules, including package export modules | Purpose, responsibility and relevant architectural boundaries. |
| Classes | Purpose, semantic owner, responsibilities and significant constraints. |
| Explicit constructors | Dependencies, initialization behavior and relevant side effects. |
| Public methods | Purpose, arguments, results, exceptions, side effects and guarantees, where applicable. |
| Private methods | Purpose, relevant assumptions and non-obvious behavior. |
| Protocol classes | Capability, consuming ownership and implementation expectations. |
| Protocol methods | Behavioral contract, arguments, results, failure semantics and guarantees. |
| Properties | Meaning of the represented value and relevant constraints. |
| Dataclasses | Application concept and significant field semantics, including identity, units or sensitive fields where relevant. |
| Exception classes | Failure meaning and the conditions under which they are raised. |
| Standalone functions | Purpose, arguments, results and relevant failure behavior. |

Pay particular attention to services, repositories, Protocols, infrastructure adapters and other architectural boundaries. Keep detail proportionate to complexity and significance. Generated dataclass methods do not require handwritten replacements merely to add documentation; document the class and significant fields. Docstrings must describe actual behavior, not promise unimplemented validation or guarantees.

## Cohesion and Size

As review heuristics, 200–400 lines is often a manageable module, 400–600 warrants scrutiny, and a module over roughly 600 lines normally warrants deliberate decomposition. A folder approaching seven to ten implementation files or mixing several concerns deserves the same consideration.

These numbers are not automatic rejection thresholds. Judge cohesion, public surface, dependency direction, and how much context a reviewer must hold at once.

Prefer a missing value object, policy, focused service, or submodule over a growing chain of unrelated top-level or nested helpers. Small pure helpers remain useful when their responsibility is clear.

## Tests and Tooling

Test domain rules without framework setup. Supply service fakes explicitly through production contracts. Separate domain, orchestration, adapter, and integration checks so feedback remains useful.

Tests should exercise meaningful behavior, invariants, negative paths, and regressions. A difficult-to-replace dependency can expose implicit production wiring; extensive monkeypatching should not become the architectural substitute for injection.

Ruff, mypy, and pytest are the normal Python baseline once configured. The active project's verification contract owns exact tools, commands, dependencies and scope. Naming these tools here neither authorizes installing them nor asserts that they are configured or that a check passed; use the project's existing approved facilities.
