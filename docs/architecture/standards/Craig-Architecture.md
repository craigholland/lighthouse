---
title: "Craig Architecture"
created_date: 2026-11-21
update_date: 2026-11-30
status: APPROVED
tags: [craig-architecture, clean-architecture, solid, domain-modeling, dependency-injection, deterministic-state]
---

# Craig Architecture

Craig Architecture is an applied architectural philosophy for building maintainable systems through small, understandable increments. It gives human and AI contributors a shared direction while allowing a young system to discover its useful structure.

> Build intentionally dirty in a clean way.

Exploratory code may have provisional decomposition and naming while preserving a clear route to refactoring. Exploration does not waive the ownership, contract, import or documentation requirements below. Stable rules belong in a core that remains understandable as interfaces, storage, frameworks, and providers evolve.

## Dependency Invariant

Inner layers must not depend on outer implementation details. This remains true during exploration.

- Domain rules do not import presentation, database, transport, provider SDK, or application-startup code.
- Application services depend on inward-owned contracts for external capabilities.
- Outer adapters translate external representations and implement those contracts.
- Composition at an outer entry point selects implementations and passes dependencies explicitly.

Private execution state may stay with its owning implementation. This is not permission to retain reusable application concepts outside their semantic owner. Embedding stable reasoning in framework objects, hidden global lookup, or vendor-specific payloads makes later cleanup harder.

## Responsibilities and Boundaries

| Concern | Owns | Boundary |
| --- | --- | --- |
| Interface / delivery | Input handling, delivery validation, and translation of requests/results. | Calls application behavior; does not define stable domain outcomes. |
| Application / services | Use-case sequencing, transactions, and coordination of domain behavior and external capabilities. | Keeps stable policies in the domain and concrete adapters outside. |
| Domain | Entities, value objects, invariants, state transitions, and deterministic policies. | Can be understood and tested without a framework, database, or network. |
| Ports / contracts | Capabilities required by the consuming inner layer. | Express system vocabulary, not a mirror of a provider SDK. |
| Infrastructure / adapters | Persistence, filesystems, provider integrations, serialization mappings, and operational mechanics. | Translate at the boundary and preserve domain ownership. |

These are responsibility boundaries, not mandatory package names or separate processes. A small system need not create every layer as its own package. Runtime calls through an injected port do not reverse the source dependency rule.

## Semantic Type Ownership

Reusable native application types belong in the domain: entities, value objects, dataclasses, enumerations and other framework-independent representations of application concepts. Organize them into cohesive modules and subpackages by responsibility and subject matter. Ownership follows the meaning and consumers of a type, not its decorator, syntax or current file location.

Keep these distinctions explicit:

- Domain types represent application concepts independently of concrete frameworks, persistence and transport implementations.
- Service models validate and represent application inputs and outputs; framework-based validation models do not become domain types merely because they carry similar fields.
- Infrastructure representations describe provider payloads, storage records or implementation mechanics without independent application-level significance. Translate them at the boundary.
- Private implementation types represent exclusively internal execution state. They may remain with their owner when this preserves cohesion and does not create a competing application concept.

The private-state distinction does not exempt application-defined exceptions or application-defined capability contracts from the ownership rules below.

## Application Failure Vocabulary

Centralize all application-defined exception classes in a domain-owned errors area, organized into cohesive modules or subpackages by application concept and responsibility. Give exceptions descriptive names and document the failure conditions they represent. Keep them independent of concrete infrastructure and frameworks so the same failure vocabulary can cross architectural boundaries.

Native language, framework and third-party exceptions may still originate in their appropriate implementation layers. Translate them when the application contract requires an application-level outcome; do not create unnecessary inheritance hierarchies or a generic exception framework.

## Application Capability Contracts

Consolidate application-defined capability contracts in an application-owned contracts area, with clear consuming ownership and descriptive names. Concrete infrastructure satisfies these contracts; application services depend on them rather than on concrete implementations. Composition remains at the appropriate outer boundary.

Contracts must communicate expected behavior, results, failure semantics and guarantees, not merely signatures. Consolidation does not justify additional contracts or speculative abstraction layers.

## Persistence and Transaction Ownership

Application services decide which repository operations must succeed together and
where each transaction begins and ends. Infrastructure owns connection/session
creation, commit, rollback and cleanup. Keep native domain values independent of
persistence frameworks and translate mapped records before returning inward.

When multiple repositories must participate atomically, supply a minimal,
application-owned transaction capability explicitly. Document nesting, failure,
concurrency and uncertain commit outcomes. Repositories participate without
independently committing shared work. Do not introduce a generic Unit of Work,
hidden current-session lookup or context-local service locator merely for wiring.

Keep transactions short. Complete preliminary reads before provider, vault or
other external I/O; use a fresh final transaction and revalidate relevant state
before mutation. An implicitly started read transaction is still a transaction.
End its scope and release resources before waiting externally. A failed commit
acknowledgement does not prove rollback: reconcile known state before retrying
or deleting external resources. Database and external-store atomicity are separate
guarantees. Concrete engines, libraries, schemas and migration tools belong in
project bindings rather than this reusable standard.

## Imports and Code Documentation

Python production code and tests use absolute imports, never leading-dot relative imports. Preserve the project's declared package namespace. An import-style rule does not require packaging changes, package installation or path workarounds.

Active Python production code requires meaningful, consistent Google-style docstrings for modules, classes, constructors, methods, properties and standalone functions. Explain intent, ownership, behavioral contracts and architectural boundaries in proportion to the element's significance. Document relevant arguments, results, failures, side effects and guarantees without redundant boilerplate or restating type annotations. The [Python guidance](Craig-Architecture-Python.md#docstring-contract) defines the detailed expectations, including Protocols, dataclasses and exceptions.

These ownership and organization requirements are reusable across projects. Exact directories, package namespaces and current compliance belong in each project's binding and local contracts; a particular project's tree is not a universal Craig Architecture layout.

## Explore and Exploit

Treat maturity as architectural judgment rather than a numeric score.

An exploratory concept should have a small dependency surface and remain easy to rename, relocate, split, or discard. Avoid abstractions whose users and invariants are still unknown.

When a concept becomes stable enough to build upon, clarify its naming, move stable reasoning to its proper owner, tighten its public contract, and strengthen its tests. Do not leave a widely depended-on concept indefinitely labeled temporary.

The direction of development is deliberate: explore lightly, identify stable concepts, give them clear ownership, and use those contracts as the foundation for further work.

## Canonical State and Derived Projections

### Record Identity Standard

Every persistent application record has its own independently generated,
permanent UUID primary identity named `uid`. This includes entities, associations
and one-to-one relationship records. Application behavior generates a UUID version
4 when creating a record; persistence retains that value rather than assigning or
replacing it. Composite, auto-incrementing and natural primary keys are prohibited.
Natural business identities remain separately constrained for uniqueness.

Foreign keys use `<entity>_uid` and the referenced UUID identity type. A unique
relationship is not the record's primary identity: an association keeps its own
`uid` even when its foreign key is unique. Updates, reconnection or replacement of
relationship metadata must not regenerate an existing record's UUID.

External identifiers retain their provider-defined semantic types and meaningful
names. An external numeric ID, transient attempt/candidate identifier, correlation
value or credential reference is not automatically a persistent record primary key.
Classify identity by ownership and persistence semantics; do not mechanically rename
every occurrence of `id` or assign record UUIDs to temporary observations.

Language and storage representations belong in project bindings. This universal
standard does not require SQLite or prescribe another project's schema syntax.

Identify the authoritative state for each concept. Views, caches, summaries, indexes, and other projections derive from that state and should be rebuildable where practical.

Rendering, persistence layout, and provider payloads must not quietly become competing definitions of domain truth. Translate at boundaries and make deliberate transformations visible.

## Explicit Dependency Wiring

Prefer constructor parameters, function parameters, or small composition functions at startup and other outer entry points. Tests can supply fakes through the same boundaries.

Manual wiring is a useful starting point. A dependency-injection container earns its place when repeated wiring, object lifetimes, or environment-dependent composition becomes difficult to manage. Its APIs remain outside the core.

Avoid inner-layer service locators, global registries, and framework annotations that conceal required dependencies. Repetition at a small composition boundary is easier to repair than hidden dependency direction.

## Determinism and Observable State Changes

Prefer explicit state transitions with reproducible inputs and outputs. Supply time, random state, and external observations through defined boundaries when they affect the result.

Make units, rounding, ordering, and failure behavior explicit where they matter. Determinism supports diagnosis, replay, simulation, and meaningful automated tests; it does not imply that every external physical or provider event is deterministic.

## Code Shape and Evolution

Physical organization is an architectural choice. Make it easy for a person or an AI contributor to find a concept, identify its owner, recognize its public contract, and locate relevant tests. Organize by responsibility first, then by subject where that adds clarity. Consistent names and local contracts make the same concept traceable across layers without making their types interchangeable or requiring every repository to use the same tree.

Keep modules cohesive and files reviewable. A large service, broad folder, or brittle helper chain is a prompt to identify a missing object, policy, contract, or bounded module.

Keep public surfaces small. Components communicate through intended contracts rather than reaching into each other's private state. Reuse and extend an existing owner before creating a parallel implementation.

Favor clarity and the smallest meaningful product increment. Separate process deployment, broad frameworks, elaborate infrastructure, and general-purpose abstraction require a concrete need.

## Applying the Philosophy

Use [planning and decomposition](Craig-Architecture-Planning-And-Decomposition.md) to shape work, [Python guidance](Craig-Architecture-Python.md) for Python implementation, [AI contributor guidance](AI_Guidance/Craig-Architecture-AI-Guidance.md) for agent execution, and the [local contract standard](Craig-Architecture-__ai__-Template.md) for nearby architectural context.

Passing tools supports judgment. Architectural correctness still requires checking responsibility placement, dependency direction, real composition, and agreement with the authoritative requirements.
