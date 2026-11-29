# Craig Architecture standards

These are the authoritative Craig Architecture standards for the new Lighthouse.
They establish architectural guidance, not application requirements or approval
to implement a domain model, service, interface, or integration.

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

## Source and adaptation

The five standards come from
[`craigholland/koios_cold` at `e186358f0bd3c151e21a25ac0b434a9fa0f1b0e7`](https://github.com/craigholland/koios_cold/tree/e186358f0bd3c151e21a25ac0b434a9fa0f1b0e7/docs/Authoritative/Canon/Architecture).
Four are unchanged. The Python supplement's Koios verification-contract link
and label now point to the [Lighthouse development contract](../../development/__ai__.md#verification-contract).
No architectural principle or requirement was changed. No Koios project
profile, runtime contract, application requirement, or code was adopted.

`_archive/` remains historical and non-authoritative. Future work must follow
the [root instructions](../../../AGENTS.md), its approved assignment, these
standards, and the nearest applicable local contract.
