---
title: "Craig Architecture AI Contributor Guidance"
created_date: 2026-11-21
update_date: 2026-12-07
status: APPROVED
tags: [ai-contributors, architectural-review, local-contracts, task-intake, evidence, scope-discipline]
---

# Craig Architecture AI Contributor Guidance

AI contributors apply [Craig Architecture](../Craig-Architecture.md) through explicit context, bounded changes, and honest verification. A fresh session should be able to reconstruct its assignment from durable sources.

## Orientation

Read the governing architecture, project development profile, assigned work, and nearest local `__ai__.md`. Read relevant parent contracts and language guidance. Identify the actual repository, branch, PR target, source owners, and verification commands before mutation.

Use chat context to assist orientation. Preserve durable scope, decisions, acceptance criteria, and handoff state in the appropriate repository or task surface.

## Before Implementation

- Identify the layers and concepts affected.
- Distinguish exploratory decomposition from mandatory ownership rules. Identify reusable native application types, service models, infrastructure representations and exclusively private execution state by meaning and consumers, not decorators.
- Locate the domain-owned errors area and the consuming application's consolidated contracts area in the project binding. Application exceptions and Protocols require cohesive organization and documented failure/behavioral contracts; do not invent additional abstractions to populate these areas.
- Search existing owners, callers, tests, configuration, and composition before adding a new abstraction.
- Choose the smallest semantically meaningful change that satisfies the task.
- Inspect target modules for size, cohesion, helper depth, and dependency problems.
- Surface conflicting requirements and genuinely missing decisions; continue independent authorized work when possible.

Agree on a bounded outcome and finish line within the approved milestone, operating assumptions and quality target. Keep required behavior distinct from optional hardening while preserving applicable project verification requirements.

Delegate cohesive outcomes with a clear owner, scope, prerequisite contracts and review responsibility. Coordinate questions and revisions directly within existing authority; reserve Owner decisions for the Owner.

At genuinely new technical boundaries, the responsible contributors briefly challenge ownership, assumptions, dependencies and failure behavior, then agree on observable acceptance evidence. Establish contracts incrementally before consumption.

Keep acceptance expectations in existing task and PR records. These practices introduce no separate process specifications, mandatory checklists or report templates, or additional approval stages.

## During Implementation

Preserve inward dependency direction and translate external representations at boundaries. Keep stable rules and authoritative state with their owners. Supply required dependencies explicitly.

Reusable native application types belong in the domain. Centralize application-defined exceptions there and consolidate application-defined Protocols with the consuming application layer. Keep Pydantic service models and implementation-specific infrastructure representations distinct; private execution state may stay local without creating competing application concepts.

For Python, use absolute imports in production and tests under the existing project namespace. Never use leading-dot imports or introduce packaging/path changes to satisfy this rule. Apply the [Google-style docstring contract](../Craig-Architecture-Python.md#docstring-contract) throughout production code, especially at service, repository, Protocol and adapter boundaries. Document intent, ownership, inputs/results, failure semantics and meaningful guarantees proportionately, including private assumptions and property/field semantics.

Maintain task scope. Unrelated cleanup, new features, or changes to design decisions need their own scope rather than being bundled into a convenient edit. Existing user authorization remains valid for necessary in-scope work.

Newly approved standards do not prove that existing code already conforms or authorize an unassigned migration. When remediation is phased, distinguish approved requirements, observed implementation and specific outstanding gaps. Change only the authorized pass; do not silently waive a rule or start the next pass while documenting it.

## Reconcile Local Contracts

Read each affected section as a whole. Update current purpose, exports, file responsibilities, dependencies, cross-folder assumptions, and verification when their meaning changes.

Delete or move stale statements. Keep unresolved present limitations in Known Gaps. Completed tasks, reviews, and release history belong in delivery records. A new bullet or refreshed verification timestamp does not by itself make a local contract current.

## Verification and Review

Run the actual project verification contract. Record exact commands, working directory, results, and the checked commit when available. Explain skipped or blocked checks without relabeling them as passes.

Cover applicable setup, configuration/wiring, representative operation and recovery for the capability being claimed. Explain inapplicable areas briefly; do not invent functionality or tests to fill them. Confirm the actual consumer's readiness before timed acceptance work.

Inspect changed behavior and relevant neighboring context. Tests and generated artifacts can support a review, but do not replace reasoning about invariants, public contracts, or actual caller-to-implementation wiring.

Complete the agreed acceptance pass before returning consolidated required corrections tied to approved requirements or concrete operating problems.

Following revisions, inspect the changed source and refresh affected checks. Reuse applicable evidence for unchanged behavior after checking its source and assumptions. Do not attribute readiness to a commit that was not checked.

## Diagnostics and Blocked Work

State what is paused, what independent authorized work can continue, and the evidence required to resume. Preserve minimal safe evidence before teardown; keep credentials and protected data out of diagnostic artifacts.

Distinguish product failures from fixture, tooling, configuration or process-lifetime failures before choosing a correction. Test one concrete hypothesis with a bounded change and an observed result.

Unless the project explicitly sets another limit, after three unsuccessful attempts at the same problem, stop work on that problem; record the attempts, unresolved cause and impact, and continue independent work where possible. Renaming the problem does not reset the count. Revisit with new evidence or a change of approach agreed within existing authority. Required unresolved behavior remains visible and cannot be marked complete.

## Handoff

State the objective, actual changes, PR and checked head, verification performed, next actor, and authorized next action. Distinguish what worked, what failed, what was cleaned up and what remains unknown. Keep review, merge execution, release, and Owner decisions distinct according to the project binding.

Do not claim independent QA for self-review. If the same person or agent holds several responsibilities, make the active responsibility and verification limits explicit.

## Drift Signals

Look for core code importing framework or provider shapes; policy hidden in orchestration; competing canonical state; missing or stale contracts; broad folders; giant files; fragile helper chains; and plans with overlapping ownership.

When a signal matters to the current task, correct it within authorized scope or report the concrete issue and owner. Avoid quietly normalizing it as an acceptable permanent boundary.
