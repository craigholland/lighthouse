# Agent Registry Retrospective: Recoverable Knowledge and Reset Position

**Date:** 2026-12-04  
**Status:** Working retrospective for future reference; not an implementation specification or authorization.

## Purpose

This document preserves the useful conclusions from the December 4 discussion about the Agent Registry initiative following Lighthouse 0.2.0. It is intended to help a future reset retain valuable knowledge without inheriting the current implementation's complexity.

The central recommendation is to preserve the 0.2.0 application foundation, freeze the current Agent Registry implementation as historical work, and selectively recover concepts, findings and evidence. The existing implementation is not presumed to be the starting point for future development.

## 1. What is worth keeping?

### A. The Lighthouse 0.2.0 foundation

The 0.2.0 application is the stable foundation to preserve:

- React, TypeScript, Tailwind and Tauri.
- Python/FastAPI backend.
- PostgreSQL, SQLAlchemy and Alembic.
- OpenBao credential management and Caddy infrastructure.
- GitHub integration and Project/repository management.
- Established domain, services and infrastructure separation.
- Dependency injection and explicit transaction management.

The `0.2.0` tag points to commit `d4a6c6d7596554423b4435badaa39c6b55778e4f`. The pre-Agent-Registry development baseline had the same source tree (`4841a8886decb8c6f2dcb1f048d77498beac4e4b`). This provides a clear and reproducible reset point.

### B. Domain knowledge and architectural discoveries

Retain the concepts and lessons, not necessarily their current implementations.

| Discovery | Knowledge worth retaining |
|---|---|
| Agent identity differs from execution identity | An Agent and its Runtime are conceptually distinct. |
| Runtime differs from Machine | Hosting infrastructure should not define Agent identity. |
| Registration is not authentication | Knowing an Agent exists does not establish trust. |
| Authentication is not authorization | A valid Runtime identity does not grant unrestricted application access. |
| Connectivity is not availability | A connected Runtime does not necessarily mean its Agent is available. |
| Capability is not permission | Declaring a capability must not grant authority. |
| Observation is not verification | An Agent's report is not independently verified merely because it was received. |
| Recovery is a security boundary | Restoring historical data must not resurrect revoked authority. |

These distinctions are useful architectural knowledge. They do not, by themselves, justify implementing every associated entity, lifecycle, credential, history or recovery mechanism in advance.

### C. Security and reliability lessons

Keep the findings as reference material. Reconsider each implementation only when a concrete product requirement warrants it.

Useful discoveries include:

- Credential rotation and revocation.
- Idempotency and uncertain operation outcomes.
- Replay prevention.
- Database restoration and external trust reconciliation.
- Concurrent lifecycle transitions.
- Audit integrity.
- Session expiration and replacement.
- Preventing stale observations from being treated as fresh evidence.

The existing Owner authentication framework, Runtime signing protocol, Machine certificate infrastructure and protected recovery machinery should not automatically be carried forward wholesale. Their requirements and proportionality need to be reassessed against the actual product and deployment model.

### D. Verification evidence and test discoveries

Preserve the testing work as historical engineering evidence, including discoveries about:

- PostgreSQL transaction behavior.
- Windows native credential handling.
- Cryptographic request signing.
- Failure recovery and uncertain outcomes.
- Resource cleanup.
- Concurrency and capacity.
- Runtime heartbeat and observation behavior.

The Pass 4 49-case acceptance matrix and G1 evidence are useful records of failure modes investigated and tests performed. They should be treated as a reference library, not as a permanent checklist or mandatory starting point for future development. Evidence must retain its original scope and limitations; a test result is not broader acceptance than it actually demonstrates.

### E. Engineering-process lessons

The initiative exposed several process risks worth remembering:

1. Architectural investigations can become disproportionately large.
2. Documentation can become a second implementation that itself requires maintenance.
3. AI-assisted development can generate more complexity than the human Owner can reasonably oversee.
4. An extensive acceptance matrix can become a project of its own.
5. Upfront engineering for hypothetical security scenarios can delay validation of the product.
6. Multiple layers of authorization, evidence and process can make ordinary changes prohibitively expensive.
7. Human comprehension, context reconstruction, token consumption and agent execution cost are real engineering constraints.

If an engineer or AI agent must consume tens of thousands of words of issue history merely to understand the current state of a feature, the project's information architecture needs improvement. Historical context should be available without being a prerequisite for understanding the present system.

## 2. What should not be carried forward as active implementation?

The following work should be retained historically but should not be treated as binding implementation requirements for a reset:

| Existing work | Recommended disposition |
|---|---|
| Pass 1 Owner security implementation | Reassess requirements; rebuild only what is justified. |
| Pass 2 Registry implementation | Retain identity and lifecycle concepts; reconsider the implementation. |
| Pass 3 Runtime trust infrastructure | Defer until actual Runtime integration establishes the need. |
| Pass 4 autonomous Connector | Defer until a real Agent integration requires it. |
| Presence and operational observation framework | Begin with only the observations needed by an actual workflow. |
| Capability manifest and evidence framework | Defer until demonstrated product requirements justify the machinery. |
| 49-case G1 acceptance framework | Archive as historical engineering evidence, not a standing project gate. |
| Existing five-pass roadmap | Retire as the active development plan. |
| Extensive handoffs and design documents | Preserve historically; do not make them mandatory reading for future contributors. |

This is not a judgment that every component is technically wrong or useless. It is a decision not to grant existing implementation the presumption of continued use. Concepts may be reused; code and abstractions must earn their place against the new requirements.

## 3. Repository preservation and reset position

The recommended disposition is:

- **Preserve `main` at Lighthouse 0.2.0** as the stable reference point.
- **Freeze the current Agent Registry development work.** Do not merge PR #77 as part of this retrospective decision.
- Preserve the post-0.2.0 branches, commits, PRs, issues, reviews, documentation, tests and verification evidence as historical records.
- When future development is authorized, establish a fresh development baseline from 0.2.0.
- Do not cherry-pick existing Agent Registry implementation merely to avoid rewriting it. Reuse a specific component only after identifying a concrete requirement and independently assessing whether the implementation is appropriately simple.

Relevant historical references:

- [Lighthouse 0.2.0 release](https://github.com/craigholland/lighthouse/releases/tag/0.2.0)
- [Pass 1 implementation — PR #70](https://github.com/craigholland/lighthouse/pull/70)
- [Pass 2 implementation — PR #72](https://github.com/craigholland/lighthouse/pull/72)
- [Pass 3 implementation — PR #74](https://github.com/craigholland/lighthouse/pull/74)
- [Pass 4 architecture — PR #76](https://github.com/craigholland/lighthouse/pull/76)
- [Pass 4 implementation and G1 evidence — PR #77](https://github.com/craigholland/lighthouse/pull/77)
- [Pass 4 initiative — Issue #75](https://github.com/craigholland/lighthouse/issues/75)

Preserving history is not the same as preserving the implementation as the future architecture.

## 4. Direction for future architecture

The guiding principle should be:

**Build the smallest functional system that demonstrates the product's intended value—not the smallest system that theoretically supports every future requirement.**

A future vertical slice might demonstrate:

1. The Owner registers an Agent.
2. The Agent has a working connection to its actual execution environment.
3. The Owner associates the Agent with a Project and an explicit role.
4. Lighthouse sends a message and receives a response.
5. Two independent Agents exchange information and contribute to the same Project.

This is an illustrative product objective, not an implementation specification.

As that workflow is built, real requirements will emerge. Runtime identities, stronger authentication, message delivery guarantees and persistent role assignments may prove necessary. Implement them when their need is demonstrated, using the simplest architecture that satisfies the requirement.

A governing constraint for future work should be:

> Every architectural component must justify its existence through a concrete product requirement, not merely through a hypothetical future scenario.

This does not mean compromising security or reliability. It means making complexity earn its place and keeping the system understandable to the human Owner and the engineers and AI agents working on it.

## Scope and authority

This retrospective records a working direction for discussion. It does not:

- Approve a replacement architecture or implementation plan.
- Authorize new Agent, Runtime or production operations.
- Authorize merging PR #77 or closing existing issues.
- Require deletion of historical code, documentation or evidence.
- Declare the existing implementation technically unsound in every respect.

The objective is to preserve what was learned while avoiding the assumption that the current Agent Registry implementation must be completed, refactored or inherited.
