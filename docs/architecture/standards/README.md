# Craig Architecture standards

These are the authoritative Craig Architecture standards for the new Lighthouse.
They establish architectural guidance, not application requirements or approval
to implement a domain model, service, interface, or integration.

The mandatory [Record Identity Standard](Craig-Architecture.md#record-identity-standard)
requires independent immutable UUID primary keys named `uid`, UUID foreign keys
named `<entity>_uid`, application-owned UUIDv7 generation and separate natural-key
uniqueness. External/transient identifiers retain their own semantics. The Python
supplement and Lighthouse bindings define the native/storage representations.

- [Craig Architecture](Craig-Architecture.md): dependency direction, responsibility
  boundaries, explicit wiring, state ownership, and incremental evolution.
- [Python guidance](Craig-Architecture-Python.md): Python architecture guidance;
  the root [project metadata](../../../pyproject.toml) and
  [development contract](../../development/__ai__.md#verification-contract)
  define the approved runtime baseline and current verification.
- [Planning and decomposition](Craig-Architecture-Planning-And-Decomposition.md):
  bounded work, integration ownership, and reviewable delivery.
- [Local contract standard](Craig-Architecture-__ai__-Template.md): the sections
  and maintenance rules for local `__ai__.md` guidance.
- [AI contributor guidance](AI_Guidance/Craig-Architecture-AI-Guidance.md):
  orientation, scope discipline, verification, and handoff.

## Lighthouse bindings and remediation status

The [Lighthouse architectural bindings](../lighthouse-bindings.md) specify this
project's domain/errors/contracts/model paths, existing `src.backend` namespace
and current noncompliance. The reusable standards require semantic native-type
ownership, centralized application exceptions, consolidated consuming Protocols,
absolute Python imports and meaningful Google-style production docstrings.
They do not prescribe Lighthouse's exact tree for other projects.

Passes 1 and 2 established standards and structural ownership. The Owner-authorized
Pass 3 documents the explicit production implementation and investigates actual
compliance without changing executable behavior. The [bindings](../lighthouse-bindings.md)
describe current ownership and remaining limits; the PR delivery record contains
the qualitative assessment and unresolved findings. Documentation coverage and
passing checks are not a blanket architectural or operational readiness claim. Use the
[development contract](../../development/__ai__.md#verification-contract) for
Lighthouse's existing verification environment, not new tooling.

## Source and adaptation

The five standards come from
[`craigholland/koios_cold` at `e186358f0bd3c151e21a25ac0b434a9fa0f1b0e7`](https://github.com/craigholland/koios_cold/tree/e186358f0bd3c151e21a25ac0b434a9fa0f1b0e7/docs/Authoritative/Canon/Architecture).
The core, Python and AI contributor standards now incorporate the Owner-approved
Pass 1 requirements. Broad exploratory co-location language is constrained by
semantic ownership; project layout and verification choices remain project-bound.
Planning/decomposition and the local-contract template are unchanged. The original
Python guidance's project-specific verification link is replaced by a reusable
rule; Lighthouse's commands and namespace are bound locally above. No Koios
runtime profile, application requirement or code was adopted.

`_archive/` remains historical and non-authoritative. Future work must follow
the [root instructions](../../../AGENTS.md), its approved assignment, these
standards, and the nearest applicable local contract.
