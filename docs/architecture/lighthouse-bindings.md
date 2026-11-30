# Lighthouse architectural bindings

These bindings apply the reusable [Craig Architecture standards](standards/README.md)
to Lighthouse. They record the Owner-approved remediation requirements and the
observed implementation separately. The standards define semantic ownership;
the paths and namespace below are Lighthouse-specific, not a required layout for
other Craig Architecture projects.

## Required placement and conventions

| Concern | Lighthouse binding |
| --- | --- |
| Reusable native application types | `src/backend/domain/`, in cohesive modules/subpackages by responsibility and subject matter. Includes framework-independent dataclasses, entities, value objects and enumerations. |
| Application-defined exceptions | Centralized in `src/backend/domain/errors/`, grouped by application concept/responsibility, with descriptive names and documented failure conditions. No concrete framework/infrastructure dependencies or generic exception framework. |
| Application-defined `typing.Protocol` classes | Consolidated in `src/backend/services/contracts/`, in cohesive, descriptively named modules. The consuming application layer owns each contract; concrete infrastructure implements it. Document behavior, results, failures and guarantees as well as signatures. |
| Pydantic service models | `src/backend/services/models/` owns validated application input/output representations. They remain distinct from native domain types. |
| Infrastructure representations | Provider payloads, persistence records and OS-specific structures without independent application meaning stay with the appropriate infrastructure implementation. |
| Private execution types | Exclusively internal state may stay with its implementation when cohesive and not a competing application concept. This is not an exception to application exception/Protocol placement. |
| Python imports | Absolute imports throughout active production code and tests, using the existing `src.backend` namespace. No leading-dot imports, namespace change, packaging restructure, project installation prerequisite or `PYTHONPATH` workaround. |
| Python docstrings | Meaningful Google-style docstrings throughout active production code, following the [element-by-element contract](standards/Craig-Architecture-Python.md#docstring-contract). |

For example, use `from src.backend.domain.project import Project` and
`from src.backend.services.contracts.project_repository import ProjectRepository`.
Both paths exist in the current structure. Imports use canonical owning modules;
there are no forwarding modules or deprecated import aliases.

Services depend on application contracts rather than concrete infrastructure.
The appropriate outer boundary selects and injects implementations. Consolidation
does not authorize additional Protocols, a repository framework, dependency
containers or other speculative layers. Domain types and exceptions remain
framework- and infrastructure-independent; moving a file cannot replace that
dependency check. In particular, existing credential privacy, redacted
representations and translation boundaries are preserved by structural relocation.

## Current implementation and remaining limits

The requirements above are approved. Structural placement and absolute imports
are implemented. Production docstrings now document explicit modules, classes,
constructors, methods/properties and standalone/nested functions. Coverage does
not certify behavior, live compatibility or the absence of debt. Current ownership is:

| Current location/state | Responsibility |
| --- | --- |
| `domain/github/identity.py` | `GithubApp`, `GithubUser` and `GithubOwner`: native application identities, independent of transport/provider implementations. |
| `domain/github/authorization.py` | `DeviceGrant`, `GithubTokens`, `AuthorizationBinding` and `VerifiedSelection`: backend authorization values/evidence. Secret fields retain `repr=False`; domain placement grants no serialization/logging permission. |
| `domain/errors/project.py`, `domain/errors/github.py` | `ProjectNotFoundError`, `DuplicateRepositoryError`, `ProjectRepoAccountNotFoundError` and `ProjectAssociationError`; GitHub ProviderError/CredentialError/FlowError retain their existing semantics. |
| `services/contracts/` | `ProjectRepository`, `RepoAccountRepository`, `GithubProvider`, `CredentialStore` and `AuthorizationBindingRepository`, in corresponding descriptive modules; consuming ownership and operation signatures are preserved; the Project Protocol now explicitly requires unique repositories, existing owners and immutable associations. |
| `services/models/registration.py` | `RegistrationResult`, an unchanged native service-output wrapper containing a Pydantic `RepoAccountModel`. It is not a framework-independent domain concept. |
| Active Python production and tests | Absolute imports, including package exports, fixtures and outer composition. No path/package installation workaround. |
| Production docstrings | Google-style contracts describe actual behavior, failure/resource ownership and limits. Protocol documentation distinguishes production semantics from partial test-double behavior. |

`RegistrationResult` exposes an ownership conflict if moved mechanically into
the domain: its existing `account` field depends on a service/Pydantic model.
Keeping its unchanged service-output representation in `services/models/` resolves
placement without introducing that outward domain dependency. Replacing the field,
changing the return contract or designing a domain-only result requires separate
Owner direction; documentation remediation performs neither.

`_Attempt` remains exclusively private authorization execution state. The Windows
`_Credential` structure and urllib `_NoRedirect` implementation remain in
infrastructure. `EmptyRequest`, `SelectionRequest` and `GithubRequestBoundary`
remain transport-specific request/middleware types at the API boundary; they are
not reusable native domain concepts. Existing Project/Repo Account Pydantic models
remain in `services/models/`. These classifications follow meaning and consumers,
not decorators. Application concepts cannot be designated private to evade ownership.

## Pass boundaries and verification

The standards and three-pass structural/documentation remediation are merged.
[Add Project Pass 1](../development/projects.md) extends the existing Project owners
with permanent repository/owner identity, focused updates and SQLite constraints.
Project DDL recognition and the explicit operator replacement command stay with
infrastructure/database, not startup, domain or application services. Shared
foreign-key activation precedes the existing adapter transaction model; no journal
or credential-storage policy changes. The live database remains untouched during
implementation/review. Discovery and UI registration require subsequent authority.

Current operational/verification limits remain explicit:

- Project test storage matches its revised duplicate/missing-owner/missing-save
  and association guarantees. Account/binding doubles still differ on some duplicate
  and refresh-state persistence semantics; service tests are not full port conformance.
- Provider socket timeouts and between-page elapsed checks are not a hard total
  deadline. Cancel invalidates local state, not an executing network operation.
- Vault, metadata and binding commits are separate. Crashes can require cleanup or
  reconnection; attempts/results and browser CSRF do not survive process restart
  or coordinate multiple API workers.
- Strict non-modifying SQLite reads can reject WAL/contention instead of providing
  universal concurrent-read availability.
- Native binding readiness is not vault writeability. Authorization is Windows-
  specific. The Owner confirmed the bounded live Repo Account workflow before
  Project Pass 1; synthetic checks remain separate from operational evidence.
- Global Agent identity, project roles and declared permissions remain foundations.
  Role assignment, agent authentication/enforcement and two-way communication are
  not implemented. Browser Origin/CSRF is not an agent authority model.

Do not consult or modify `_archive/`. These limitations are not permission to
silently expand current functionality or weaken the governing standards.

Use the existing [Lighthouse verification contract](../development/__ai__.md#verification-contract).
Inspect every active Python import, domain purity, contract/error ownership,
cycles and import-time side effects. Inventory required production docstrings and
manually assess their meaning, including overloads and nested functions. Verify
operator examples and Markdown links, full backend/frontend checks and locked
Rust/dependency checks. Preserve frontend implementation, configuration, dependency
and archive blobs; do not consult archived content. Project replacement verification
uses isolated test files only and demonstrates backup, rollback, relationship
preservation and safe re-execution. Record the checked commit and independent
whole-change review in the PR; passing tests alone do not establish correctness.
Craig alone authorizes merge, live replacement and successor work.
