# Product Definition

A Product Definition gives the Owner and people or agents in other roles a shared basis for decisions throughout a Product’s life. The Chief Product Officer (CPO) owns discovery and synthesis. The Owner owns Product intent and consequential choices. Keep the scope of each decision visible when another role acts on it.

| Start with the question | Canonical file for an agent | Publication for a person | Authoring guide |
| --- | --- | --- | --- |
| Why pursue or continue investing in this Product? | `opportunity.json` | `opportunity.publication.md` | [Opportunity](opportunity/README.md) |
| What is the whole Product, how does it work and why does it matter? | `product_vision.json` | `product_vision.publication.md` | [Product Vision](product_vision/README.md) |
| What will we deliver first, and how will we know it is delivered? | `mvp_scope.json` | `mvp_scope.publication.md` | [MVP Scope](mvp_scope/README.md) |
| What evidence would change our next decision? | `validation_criteria.json` | `validation_criteria.publication.md` | [Validation Plan](validation_criteria/README.md) |

**Starting discovery.** Read the [operating guide](guide.md), then begin with what the Owner brings. Open a specialist guide when its question becomes relevant. When resuming, consult the working record, latest canonical decisions and last handoff before asking the Owner to repeat anything.

**Using an existing definition.** Open the publication that answers your question. Use the record IDs in its closing sections, or `show`, for status, source and qualifications. For example, an engineer looking up a behavior can retrieve its feature, the capability’s intended benefit and applicable Product context with `show PV-BHV-001`. A producer can start with Opportunity and inspect a single risk decision, including its conditions. See the [tool commands](tools/README.md) and the [eight-file worked example](tools/tests/fixtures/).

A completed engagement maintains these eight files together. Field-oriented operational Markdown (`opportunity.md`, `product_vision.md`, `mvp_scope.md`, `validation_criteria.md`) is available on demand. Working notes support continuity. The package’s authority comes from the four sourced canonical records. The [shared schema](common.schema.json) and four document schemas define the portable contract.
