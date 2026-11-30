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

For example, the existing domain import is
`from src.backend.domain.project import Project`. After the separately authorized
Protocol relocation, its import will be
`from src.backend.services.contracts.project_repository import ProjectRepository`.
The latter path is a required destination, not an existing module in Pass 1.

Services depend on application contracts rather than concrete infrastructure.
The appropriate outer boundary selects and injects implementations. Consolidation
does not authorize additional Protocols, a repository framework, dependency
containers or other speculative layers. Domain types and exceptions remain
framework- and infrastructure-independent; moving a file cannot replace that
dependency check. In particular, existing credential privacy, redacted
representations and translation boundaries must survive later relocation.

## Current implementation and known noncompliance

The requirements above are approved. **The structural and code-documentation
remediation has not been performed.** These observations describe the current
implementation, not permanent exceptions to the standards:

| Current location/state | Required reconciliation, deferred from Pass 1 |
| --- | --- |
| `services/github_contracts.py` mixes reusable native types, exceptions and Protocols. Its dataclasses include `GithubApp`, `GithubUser`, `GithubOwner`, `DeviceGrant`, `GithubTokens` and `AuthorizationBinding`. | Relocate reusable application types to cohesive domain modules; separate errors and consuming contracts according to the bindings above. Classification follows semantic ownership, not every use of `@dataclass`. |
| `ProjectNotFoundError` is defined in `services/project_service.py`; `CredentialError`, `ProviderError` and `FlowError` in `services/github_contracts.py`. | Centralize application-defined exceptions in `domain/errors/`, retaining meaningful failure semantics and descriptive documentation. |
| `ProjectRepository` and `RepoAccountRepository` are in sibling service modules; `GithubProvider`, `CredentialStore` and `AuthorizationBindingRepository` are in `services/github_contracts.py`. | Consolidate existing Protocols in `services/contracts/`; preserve consuming ownership and document behavioral expectations. |
| Relative imports remain across backend layers and export modules. | Convert active Python production/test imports to absolute paths in a separately authorized structural pass. Existing tests already use absolute `src.backend` imports. |
| Many production classes, constructors, methods, properties and Protocol members lack meaningful docstrings or have only short summaries. | Apply the Google-style contract in the separately authorized documentation/compliance work; do not report this as completed by updating Markdown. |

Private attempt execution state such as `_Attempt` and the Windows-specific
`_Credential` structure illustrate why classification is semantic. Neither must
be moved into the domain merely because it is a native Python class. Reusable
application concepts cannot be designated private just to retain their present
location. Other service types require the same responsibility/dependency review
when their remediation is authorized; this document is not an exhaustive audit
or a new implementation design.

## Pass boundaries and verification

1. **Pass 1 — formalize standards:** documentation only. Reconcile the core,
   Python and AI guidance, these project bindings and affected local contracts.
2. **Pass 2 — structural remediation:** requires separate Owner authorization.
   No classes, modules or imports are moved or converted in Pass 1.
3. **Pass 3 — documentation and final compliance review:** requires separate
   Owner authorization. Production docstrings and final compliance are not
   claimed complete in Pass 1.

Pass 1 changes no production/test implementation, dependency, configuration,
schema, API or runtime behavior. It does not authorize further features or the
next remediation pass. Do not consult or modify `_archive/` for this work.
Current-state contracts record outstanding gaps without waiving the approved
requirements. Future authorized implementation must follow the new standards.

Use the existing [Lighthouse verification contract](../development/__ai__.md#verification-contract).
For this documentation-only pass, verify Markdown targets/anchors and references,
whitespace, and that every changed tracked file is authorized documentation.
Compare protected implementation, tests, configuration, dependencies and archive
tree identity to the verified `development` baseline. Record actual checks,
reviewed commit and independent technical review in the PR; do not present a
passing regression suite as proof of architectural compliance. Craig alone
authorizes merge and the start of the next pass.
