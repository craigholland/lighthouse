# Codex / Dot Implementation Handoff
# Lighthouse — Agent Registry Pass 2
## Core Identity & Registry

**Project:** Lighthouse
**Repository:** https://github.com/craigholland/lighthouse
**Target Branch:** `development`
**Pass:** 2 of 5
**Implementation Owner:** Dot — Implementation Engineer
**Lead Engineer / Independent Reviewer:** Codex
**Project Owner / Merge Authority:** Craig
**Authorization:** Pass 2 implementation authorized. Live operational changes remain subject to separate approval.

---

# 1. Mission

Implement Pass 2 of the Lighthouse Agent Registry initiative.

Pass 2 establishes the persistent identity and lifecycle foundation for:

1. Agent.
2. Agent Runtime.
3. Machine.
4. Runtime-to-Machine Association.

The objective is to give the human Owner the ability to register, inspect and manage Agents, their independently operating Runtimes and the Machines on which those Runtimes are intended to operate.

The completed increment must provide:

- Domain-owned identity and lifecycle models.
- PostgreSQL persistence.
- Historical Runtime-to-Machine association records.
- Owner-authorized registration and management.
- Explicit lifecycle transitions.
- Parent/child eligibility enforcement.
- Auditable state changes.
- Owner-facing management UI.
- Actual PostgreSQL concurrency and integrity verification.

**Pass 2 establishes registered identities, not authenticated or operational Agents.**

A Runtime created in this pass is not yet enrolled, authenticated, connected or available for work.

Those capabilities belong to Pass 3 and Pass 4.

# 2. Authoritative Documents

Read and follow:

1. `docs/architecture/agent-registry-identity.md` — Specification v2.3.
2. `docs/development/agent-registry-roadmap.md`.
3. `docs/development/agent-registry-pass1-design.md`.
4. `docs/development/agent-registry-pass1-handoff.md`.
5. `docs/development/agent-registry-pass1-preflight.md`.
6. `AGENTS.md`.
7. `docs/architecture/standards/README.md`.
8. `docs/architecture/lighthouse-bindings.md`.
9. `src/backend/__ai__.md`.
10. `src/frontend/__ai__.md`.
11. `docs/development/__ai__.md`.

Also inspect the current Owner authentication, audit, repository and transaction implementation.

The Agent Registry Specification v2.3 is the architectural authority.

The roadmap defines the intended Pass 2 scope.

The merged Pass 1 implementation defines the actual security and infrastructure interfaces that Pass 2 must consume.

Do not consult `_archive/` or superseded implementation proposals.

# 3. Merged Baseline

Pass 1 was merged through PR #70.

Merge commit:

`f3b693dc1bddc9254dee89acfcf9a43157bd437d`

Pull request:

https://github.com/craigholland/lighthouse/pull/70

The previous Pass 1 implementation head was:

`aad97e367127e3770a83e09ca4b27497efc027cf`

The expected current Alembic head is:

`20261202_07`

Before implementation:

1. Fetch the current repository state.
2. Verify that PR #70's merge commit is present in `development`.
3. Confirm the current `development` head.
4. Verify the actual Alembic head.
5. Inspect any subsequent changes.
6. Confirm the working tree is clean.
7. Establish a new feature branch from the current `development` head.

Use the current verified branch head if it has advanced beyond the merge commit above.

Suggested feature branch:

`dot/agent-registry-pass2`

Do not implement against a stale checkout.

Do not reset or overwrite existing work.

Do not modify `main` or commit directly to `development`.

# 4. Existing Architecture to Reuse

Pass 1 established the following capabilities.

**Owner authentication and authorization**

- `src/backend/services/owner_admission.py`
- `src/backend/services/owner_session_authority.py`
- `src/backend/services/owner_fresh_verification.py`
- `src/backend/services/owner_write_fence.py`
- `src/backend/services/contracts/owner_mutation_authority.py`
- `src/backend/services/api/owner_api.py`

**Audit**

- `src/backend/domain/owner_audit.py`
- `src/backend/services/contracts/owner_audit_repository.py`
- `src/backend/infrastructure/database/repositories/owner_audit_repository.py`

**Persistence and transactions**

- Existing `Database` and `RepositoryScope`.
- Existing `TransactionManager`.
- Existing SQLAlchemy session and repository implementations.
- Existing Alembic migration conventions.

**Existing application services**

- `ProjectService`.
- `RepoAccountService`.
- Existing registration services.

**Frontend**

- Existing Owner authentication gate.
- `src/frontend/src/api/localSession.ts`.
- `src/frontend/src/api/nativeTransport.ts`.
- Existing Workspace navigation.
- Existing form, detail, error and state-panel conventions.

Do not create competing implementations of these capabilities.

In particular:

- Do not create another Owner authentication service.
- Do not create another audit repository.
- Do not introduce another PostgreSQL Session factory.
- Do not introduce another transaction abstraction.
- Do not bypass the existing Owner recovery gate.
- Do not create a second frontend authentication transport.

Pass 2 extends the existing architecture.

# 5. Preliminary Repository Investigation

Before implementation, inspect the actual merged code.

At minimum, examine:

- `src/backend/domain/agent.py`
- `src/backend/domain/project_role.py`
- Existing domain error organization.
- Existing Project and Repo Account service patterns.
- Existing Owner API middleware and route admission.
- `OwnerApi`.
- `OwnerSessionFence`.
- `OwnerWriteFence`.
- `OwnerAuditRepository`.
- `Database.open()` and repository scope.
- Existing ORM model registration.
- Current Alembic migration chain.
- Existing PostgreSQL fixtures and concurrency tests.
- `src/frontend/src/components/Workspace.tsx`
- `src/frontend/src/views/Placeholder.tsx`
- `src/frontend/src/App.tsx`
- Existing frontend API clients and form components.

Record:

- Current Alembic head.
- Relevant existing public imports.
- Existing Owner API route contracts.
- Existing audit integration requirements.
- Relevant baseline test results.

If a material architectural conflict is found, bring it to Craig before changing the approved specification.

Otherwise, proceed with implementation.

# 6. Domain Implementation

Implement four cohesive domain concepts.

## 6.1 — Agent

The existing `Agent` domain object is located at:

`src/backend/domain/agent.py`

It currently uses a frozen/slotted dataclass with:

- `uid`
- `name`
- `description`

Preserve its existing identity semantics and public import.

Extend it to include an explicit domain-owned lifecycle state.

The lifecycle state must be represented in the native domain, not solely in SQLAlchemy.

The implementation may use a cohesive lifecycle enum/value object or a field on the existing dataclass.

Avoid unnecessary relocation of the existing class.

If a new package structure is introduced, preserve existing public imports through appropriate compatibility exports.

### Agent requirements

- Global application identity.
- Application-generated UUID.
- Owner-defined name and description.
- Domain-owned lifecycle state.
- Multiple child Runtimes.
- No Project association.
- No ProjectRole association.
- No model-provider identity dependency.
- No physical Machine identity.
- No hard deletion.

An Agent may exist without any Runtimes.

An Agent may exist with Runtimes that are still pending enrollment.

Registering an Agent does not establish that it is operational.

## 6.2 — AgentRuntime

Introduce an `AgentRuntime` domain object.

A Runtime represents one independently operating execution responsibility belonging to a logical Agent.

Examples:

- Codex — Lead Engineer.
- Codex — Technical Reviewer.
- Dot — Implementation Engineer.
- Claude — Research Analyst.

Each Runtime has an independent identity and belongs to exactly one Agent.

### Runtime fields

At minimum:

- `uid`
- `agent_uid`
- `name`
- `description`
- `status`

Use UUIDs for both Runtime identity and Agent reference.

Do not introduce:

- `project_uid`.
- ProjectRole.
- Work Assignment.
- Runtime Session.
- Authentication key.
- Enrollment credential.
- Connector identity.
- Capability manifest.
- Provider-specific execution fields.

Those belong to later passes.

## 6.3 — Machine

Introduce a first-class `Machine` domain object.

A Machine represents a physical or virtual host on which Agent Runtimes are intended to operate.

Examples:

- KEVEN.
- A Windows workstation.
- A Linux workstation.
- A dedicated Linux server.
- An authorized virtual machine.

### Machine fields

At minimum:

- `uid`
- `name`
- `description`
- Operating-system metadata.
- Lifecycle state.

The exact representation of operating-system metadata should remain minimal and useful.

A Machine identity is generated by Lighthouse.

Do not use a hostname, IP address, Windows SID, hardware identifier or certificate fingerprint as the Machine primary key.

Do not automatically register Machines based on network observations or host names.

Machine registration is an explicit Owner operation.

**An Owner-registered Machine is not necessarily an authenticated or trusted Machine.**

Certificate association, mTLS identity and cryptographic Machine verification belong to Pass 3.

## 6.4 — RuntimeMachineAssociation

Introduce a first-class historical association between a Runtime and a Machine.

A Runtime may be associated with no more than one active Machine at any time.

A Machine may host multiple Runtimes, including Runtimes belonging to different Agents.

### Association fields

At minimum:

- `uid`
- `runtime_uid`
- `machine_uid`
- Association start timestamp.
- Association end timestamp, nullable.
- Closure reason or equivalent historical context where appropriate.

The association must have its own independent UUID.

Do not represent the association solely as a mutable `machine_uid` field on AgentRuntime.

### Association lifecycle

- New association creates a new historical record.
- Closing an association records its end.
- Reassignment closes the previous record and creates a new record.
- Historical association records are retained.
- A closed association is never reopened or repurposed.
- A Runtime may be unassociated.
- A Machine may have multiple simultaneous Runtime associations.

An open association reserves the Runtime's single Machine-association slot.

Use an explicit historical model, not a collection of mutable foreign-key updates.

---

# 7. Lifecycle and Parent Eligibility

Implement the lifecycle states defined in Specification v2.3.

Lifecycle status is independent of authentication and connection state.

## 7.1 — Agent Lifecycle

Supported conceptual states:

- Pending registration.
- Active.
- Suspended.
- Retired.

A successfully completed Owner registration creates a registered Agent.

Do not introduce a meaningless pending state unless an actual multi-step registration workflow requires it.

Agent suspension must prevent associated Runtimes from participating.

Agent retirement must suspend associated Runtimes as specified by v2.3.

Agent reactivation must not silently reactivate child Runtimes that were suspended through the Agent lifecycle operation.

The Owner must explicitly restore individual Runtime participation.

## 7.2 — Runtime Lifecycle

Supported states:

- Pending enrollment.
- Active.
- Suspended.
- Retired.

A newly created Runtime begins in:

`pending_enrollment`

Pass 2 does not implement enrollment, so the Owner cannot simply mark an unenrolled Runtime active.

Pass 3 will establish the transition associated with successful enrollment.

A Runtime may be suspended or retired through an explicit Owner operation.

Runtime suspension:

- Preserves Runtime identity.
- Preserves its Machine association.
- Prevents participation.
- Preserves history.

Runtime retirement:

- Preserves Runtime identity.
- Preserves historical Machine associations.
- Closes its current Machine association where applicable.
- Does not physically delete the Runtime.

Reactivation must follow v2.3 and must not restore previously revoked credentials or Sessions.

In this pass, no Runtime credentials or Sessions exist to restore.

Where explicit reactivation of a previously suspended, never-enrolled Runtime is supported, return it to the appropriate enrollment-pending state rather than pretending it has authenticated.

## 7.3 — Machine Lifecycle

Supported conceptual states:

- Pending registration.
- Active.
- Suspended.
- Retired.

A successfully Owner-registered Machine may be active in the Registry.

This does not mean that it has passed mTLS authentication.

Machine suspension and retirement prevent associated Runtimes from participating.

### Machine suspension

- Preserve Machine identity.
- Preserve existing RuntimeMachineAssociation records.
- Do not silently reassign Runtimes.
- Block association-dependent participation.
- Preserve historical records.

### Machine retirement

- Preserve Machine identity.
- Preserve all historical association records.
- Close current associations as required by the lifecycle operation.
- Leave affected Runtimes without an automatically selected replacement Machine.
- Require explicit Owner-authorized reassociation.

Do not cascade-delete Runtimes when a Machine is retired.

## 7.4 — Parent Eligibility Rules

Implement explicit parent and lifecycle checks.

At minimum:

- A new Runtime requires an eligible parent Agent.
- A Runtime cannot participate through a suspended or retired Agent.
- A new Machine association requires an eligible Runtime.
- A new Machine association requires an active Machine.
- A suspended or retired Machine cannot receive new Runtime associations.
- A suspended or retired Runtime cannot receive a new Machine association.
- A Runtime whose parent Agent is suspended or retired cannot receive a new active association.
- Historical records remain readable by the authenticated Owner.

Parent checks must occur in the application service and be protected against concurrent lifecycle changes.

Do not rely exclusively on frontend filtering.

## 7.5 — Lifecycle and Connection State Are Separate

Pass 2 must not introduce connection/presence state.

The following are not Pass 2 lifecycle states:

- Connected.
- Disconnected.
- Online.
- Offline.
- Available.
- Busy.
- Awaiting input.
- Draining.

Those belong to later Runtime Session and presence work.

The UI must not imply that a Runtime is operational merely because its Registry record is active or its Machine association exists.

---

# 8. Persistence Implementation

Use the existing persistence architecture:

- PostgreSQL 17.
- Database `lighthousedb`.
- Schema `public`.
- SQLAlchemy 2.x.
- Psycopg 3.
- Alembic.

No SQLite fallback.

No startup DDL.

No additional persistence service.

No generic Unit of Work.

## 8.1 — Expected Tables

The pass is expected to introduce persistence for:

- `agents`
- `machines`
- `agent_runtimes`
- `runtime_machine_associations`

Exact naming may be refined to match existing repository conventions, but the responsibilities must remain distinct.

Do not create placeholder tables for Pass 3 or Pass 5.

## 8.2 — Identity Requirements

Every persistent record must use:

- Independently generated UUID primary key.
- Primary-key column named `uid`.
- Python `uuid.UUID`.
- PostgreSQL native UUID.
- Application-owned `uuid4()` generation.
- `<entity>_uid` foreign-key naming.

No composite primary keys.

No auto-incrementing integer IDs.

No mutable identity fields.

## 8.3 — Foreign Keys and Constraints

Implement native PostgreSQL foreign keys.

At minimum:

- AgentRuntime references exactly one Agent.
- RuntimeMachineAssociation references exactly one AgentRuntime.
- RuntimeMachineAssociation references exactly one Machine.

Use appropriate referential protection.

Do not cascade-delete historical identity records.

Normal application deletion is not supported for these entities; lifecycle retirement is the removal mechanism.

Add appropriate lifecycle check constraints.

## 8.4 — Active Machine Association Constraint

PostgreSQL must enforce:

**One open Machine association per Runtime globally.**

Use an appropriate partial unique index on Runtime UUID for association records whose end timestamp is null.

A Machine may have multiple open Runtime associations.

A suspended Machine's existing associations remain open and historically reserved.

When replacing an association:

1. Lock the relevant Runtime and association state.
2. Validate the new Machine and parent eligibility.
3. Close the previous association.
4. Create the new association.
5. Append the audit event.
6. Commit all changes together.

Close the previous association before inserting the replacement to satisfy immediate uniqueness constraints.

The operation must be atomic.

If the new association cannot be established, the previous association must remain intact through transaction rollback.

## 8.5 — Database Privileges

Extend the existing `lighthouse_runtime` privileges using least privilege.

Registry persistence requires appropriate SELECT/INSERT/UPDATE access.

Do not grant ordinary DELETE or TRUNCATE privileges for historical identity and association records.

Migration/operator privileges remain separate.

Test with the actual application database role.

Do not use a PostgreSQL superuser as proof of application privilege correctness.

## 8.6 — Alembic

Append migrations after the actual current Alembic head.

The expected current Pass 1 head is `20261202_07`.

Verify the real head before creating migrations.

Do not rewrite or reset existing migrations.

Do not introduce competing migration heads.

Test both:

- A fresh database.
- An upgraded copy of the existing populated baseline.

Preserve existing Projects, Repo Accounts, GitHub IDs, Owner records, credentials and bindings.

Update fixed table inventories in existing tests and restoration documentation.

The migration must not require deleting or resetting existing data.

---

# 9. Application Services and Contracts

Implement cohesive services using the existing application architecture.

Potential service responsibilities:

| Service | Responsibilities |
|---|---|
| AgentService | Agent registration, retrieval and lifecycle |
| AgentRuntimeService | Runtime registration, retrieval and lifecycle |
| MachineService | Machine registration, retrieval and lifecycle |
| RuntimeMachineAssociationService | Association creation, closure, reassignment and history |

These are responsibility groupings, not a mandate to create exactly four classes.

Avoid oversized services and unnecessary fragmentation.

## 9.1 — Service Inputs and Outputs

Use validated Pydantic models in the existing service model organization.

Native domain objects remain independent of Pydantic.

Repositories receive and return native domain values.

Do not expose SQLAlchemy ORM records.

## 9.2 — Application Protocols

Introduce cohesive repository Protocols under the existing contracts organization.

Potential contracts:

- AgentRepository.
- AgentRuntimeRepository.
- MachineRepository.
- RuntimeMachineAssociationRepository.

Use explicit dependency injection.

No service may instantiate its own concrete repository or database Session.

## 9.3 — Transaction Ownership

Application services own their transaction boundaries.

Infrastructure implements the existing SQLAlchemy TransactionManager.

Use the existing repository scope and shared Session.

Requirements:

- Explicit read/write scopes.
- Nested scopes join appropriately.
- Explicit rollback.
- No hidden commits inside repositories.
- No transactions spanning external I/O.
- Concurrent lifecycle and association changes are serialized.
- Database uniqueness remains the final concurrency safeguard.

## 9.4 — Audit Integration

Every successful identity or lifecycle mutation must have a corresponding application audit event.

Use the Pass 1 AuditRepository and Owner authorization mechanisms.

For successful state changes:

1. Validate Owner authorization.
2. Acquire required lifecycle/association locks.
3. Revalidate current parent and target state.
4. Perform the domain/persistence changes.
5. Append the corresponding audit event.
6. Commit all changes together.

**Audit persistence must occur before transaction commit.**

If audit append fails, the state change must roll back.

Failed attempts must use the existing separate bounded audit path after rollback where appropriate.

Do not create a second audit system.

Audit events must identify the authenticated Owner, target entity, operation and outcome.

Never record secrets or raw sensitive payloads.

### Lifecycle cascades

Where one Owner action changes multiple records, such as retiring an Agent and suspending its child Runtimes, all corresponding state changes and their audit records must be committed atomically.

Do not leave partially applied parent/child lifecycle transitions.

---

# 10. Owner-Only API

Implement explicit Owner-authorized API functionality.

The existing Owner authentication middleware already protects the backend and recovery gate.

Reuse it.

## 10.1 — Read Operations

Provide appropriate Owner-only operations for:

- Agent list and detail.
- Agent Runtime list and detail.
- Machine list and detail.
- Runtime Machine association history.

All reads must:

- Require a valid Owner Session.
- Respect the restoration/recovery gate.
- Use read-only PostgreSQL scopes.
- Return native API representations.
- Use curated errors.
- Return no-store responses.
- Avoid changing Owner idle activity as a hidden read side effect.
- Preserve historical records.

## 10.2 — Write Operations

Provide Owner-authorized operations for:

- Agent registration.
- Agent suspension/reactivation/retirement.
- Runtime registration.
- Runtime suspension/reactivation/retirement.
- Machine registration.
- Machine suspension/reactivation/retirement.
- Runtime-to-Machine association.
- Runtime association reassignment.
- Explicit association closure.

Use explicit, bounded route contracts.

Avoid generic arbitrary CRUD endpoints.

Lifecycle transitions must be explicit application operations, not unrestricted status-field patches.

## 10.3 — Existing Owner Write Fence

The current `owner_api.py` middleware denies write routes that have not been explicitly integrated.

Extend the existing Owner route and write-operation admission contracts for the new registry routes.

Do not bypass:

- Owner Session authentication.
- Restoration gate.
- Exact request-body validation.
- Operation identity.
- Owner final-write revalidation.
- Fresh-verification policy.
- Audit completion.

Use the existing `OwnerApi`, `OwnerSessionFence` and `OwnerWriteFence` mechanisms as appropriate.

Registry identity creation, association changes and lifecycle operations are consequential administrative mutations. Apply the existing operation-bound fresh-verification policy rather than inventing a weaker alternative.

Every mutation must revalidate Owner authority at the final transaction boundary.

Do not rely solely on middleware authentication performed before service execution.

No registry write endpoint may be exposed to an unauthenticated local or network caller.

Do not add a broad API prefix to the Owner write allowlist.

Enumerate the exact methods and paths.

## 10.4 — API Design

Choose route naming consistent with the existing Lighthouse API.

Possible resource shapes include:

- `/api/agents`
- `/api/agents/{uid}`
- `/api/agents/{uid}/runtimes`
- `/api/runtimes/{uid}`
- `/api/machines`
- `/api/machines/{uid}`
- `/api/runtimes/{uid}/machine-associations`

These are illustrative.

The exact routes and request/response models are the implementation engineer's responsibility.

Document the resulting API contract.

Preserve UUID representations and exact identifier semantics.

Do not expose Machine certificate metadata, Runtime Sessions or authentication information that does not exist yet.

---

# 11. Owner-Facing Frontend

Pass 2 must make the existing Workspace → Agents section functional.

Currently:

- `Workspace.tsx` contains an empty Agents panel.
- `Placeholder.tsx` displays the Agent Registry coming-soon state.
- The existing top-level Workspace sections are Projects, Agents and Settings.

Replace the Agents placeholder with the initial Owner-facing Registry interface.

## 11.1 — Preserve Workspace Navigation

Keep the existing top-level sections:

- Projects.
- Agents.
- Settings.

Do not introduce a fourth top-level Workspace section for Machines.

Machine management belongs within the Agent Registry experience.

Preserve the existing accordion behavior, focus management, accessibility and navigation conventions.

## 11.2 — Agent Management

Provide:

- Agent list.
- Agent details.
- Add Agent.
- Edit descriptive metadata where supported.
- Suspend.
- Reactivate.
- Retire.
- Runtime inventory associated with each Agent.

An Agent may exist without any Runtimes.

The UI must not require immediate Runtime creation.

## 11.3 — Runtime Management

Provide:

- Runtime list within its parent Agent.
- Runtime details.
- Add Runtime.
- Runtime lifecycle status.
- Associated Machine.
- Historical Machine association information.
- Suspend.
- Reactivate where supported.
- Retire.

A newly created Runtime must display its pending-enrollment status.

Do not offer Connect, Authenticate, Enroll or Start Session functionality.

Those belong to Pass 3.

## 11.4 — Machine Management

Provide Owner-facing Machine management within the Agents Registry experience.

Include:

- Machine list.
- Machine details.
- Add Machine.
- Owner-defined name.
- Operating-system metadata.
- Lifecycle state.
- Associated Runtimes.
- Association history.
- Suspend.
- Reactivate where supported.
- Retire.

Machine management must not imply mTLS authentication or verified network trust.

Use clear wording such as Registered rather than Connected or Trusted where appropriate.

## 11.5 — Runtime-to-Machine Association

Provide an explicit Owner workflow for:

- Associating an unassociated Runtime with a Machine.
- Viewing its current association.
- Reassigning a Runtime to another Machine.
- Viewing historical associations.
- Closing an association where authorized.

The UI must clearly identify the destination Machine before reassignment.

Reassignment must not silently create a second active association.

## 11.6 — Frontend Security and Transport

Reuse:

- Existing Owner authentication gate.
- `localSession.ts`.
- `nativeTransport.ts`.
- Existing typed API-client conventions.
- Existing UI components and error handling.

No direct browser HTTP fallback.

No unauthenticated development bypass.

No secrets in React state, Web Storage or browser caches.

Preserve existing Project and Repo Account functionality.

Use injected test-owned transports for frontend tests.

The native packaged application remains the actual administrative client.

## 11.7 — Honest Status Presentation

The UI must distinguish:

- Registered Agent.
- Registered Machine.
- Pending enrollment Runtime.
- Suspended.
- Retired.

Do not display:

- Online.
- Connected.
- Available.
- Busy.
- Authenticated.
- Enrolled.

Those are later capabilities.

An Agent with a registered Runtime is not necessarily operational.

A Runtime with an associated Machine is not necessarily authenticated.

---

# 12. Explicitly Out of Scope

Do not implement the following in Pass 2:

## Runtime Authentication and Trust

- One-use enrollment credentials.
- Enrollment protocol.
- Runtime public/private keys.
- Runtime authentication.
- Runtime Sessions.
- Session replacement.
- Fencing tokens.
- Heartbeats.
- Lease renewal.
- Connection/presence state.
- Machine certificate registration.
- Machine mTLS authentication.
- Caddy Machine identity propagation.
- Machine trust verification.
- Key rotation.
- Runtime migration protocol.

These belong to Pass 3.

## Runtime Integration and Capabilities

- Runtime Connector implementation.
- Codex App Server integration.
- Dot integration.
- Agent execution-context monitoring.
- Capability manifests.
- Capability verification.
- Operational status reporting.

These belong to Pass 4.

## ProjectRole and Communication

- ProjectRole persistence.
- RoleAssignment.
- WorkAssignment.
- Project permission enforcement for Runtimes.
- Message routing.
- Messaging.
- Acknowledgement.
- Handoffs.
- Automatic dispatch.
- Agent orchestration.
- Automatic task allocation.

These belong to Pass 5 or the future Communication Core.

## Other Exclusions

- New authentication mechanisms.
- A second Owner identity system.
- Separate Windows accounts.
- Separate Windows logon sessions.
- Redis.
- Additional infrastructure services.
- Generic Unit of Work.
- Generic authorization/policy engine.
- Hard deletion of Registry identities.
- Automatic Machine discovery.
- Automatic Agent creation.
- Project-scoped Agent identity.
- ProjectRole assignment based on capability or availability.

Do not introduce placeholders for these future capabilities.

---

# 13. Required Testing and Acceptance

Testing must extend the existing Lighthouse architecture.

Use:

- Existing unit-test organization.
- Existing PostgreSQL fixtures.
- Actual PostgreSQL 17.
- Existing frontend tests.
- Existing Owner authentication fixtures.
- Existing audit failure injection.
- Existing migration verification.
- Existing Linux/Python 3.15 verification.

Do not create a parallel test framework.

## 13.1 — Domain Tests

Verify:

- Agent identity and lifecycle.
- Runtime identity and parent Agent relationship.
- Machine identity and lifecycle.
- RuntimeMachineAssociation identity and history.
- Valid lifecycle transitions.
- Invalid lifecycle transitions.
- Parent eligibility.
- Suspension behavior.
- Retirement behavior.
- Explicit reactivation.
- No implicit child reactivation.
- No identity mutation.

## 13.2 — PostgreSQL Persistence

Using actual PostgreSQL 17, verify:

- UUID round trips.
- Native UUID primary keys.
- Native UUID foreign keys.
- Agent-to-Runtime relationships.
- Runtime-to-Machine association history.
- One open Machine association per Runtime.
- Multiple Runtimes per Machine.
- Unassociated Runtimes.
- Historical association preservation.
- Lifecycle check constraints.
- Referential protection.
- No cascade deletion.
- Correct runtime database privileges.

## 13.3 — Concurrency

Use competing PostgreSQL connections.

Verify:

- Concurrent Agent registration.
- Concurrent Runtime registration.
- Concurrent Machine registration.
- Concurrent association attempts.
- Concurrent reassignment of the same Runtime.
- Concurrent Machine retirement and association creation.
- Concurrent Agent retirement and Runtime lifecycle changes.

No race may produce:

- Multiple active Machine associations for one Runtime.
- A Runtime referencing a nonexistent Agent.
- An association referencing a nonexistent Machine.
- A Runtime associated with an ineligible Machine.
- A partially applied parent/child lifecycle transition.

## 13.4 — Lifecycle and Historical Integrity

Verify:

- Agent suspension blocks child Runtime eligibility.
- Agent retirement suspends associated Runtimes.
- Agent reactivation does not silently reactivate children.
- Runtime suspension preserves its Machine association.
- Runtime retirement preserves identity and historical associations.
- Machine suspension preserves existing associations but blocks participation.
- Machine retirement closes affected associations without deleting Runtimes.
- Reassociation creates new history rather than overwriting old records.
- Historical records remain readable by the Owner.
- Retired identities cannot be physically deleted through ordinary APIs.

## 13.5 — Owner Authentication and Audit

Verify:

- All Registry reads require Owner authentication.
- All Registry writes require explicit Owner authorization.
- Runtime-like credentials are insufficient.
- Claimed Owner UUIDs are insufficient.
- Recovery-required state blocks Registry access.
- Lifecycle changes use the existing Owner final-write fence.
- Association changes use the existing Owner final-write fence.
- Destructive operations use the approved fresh-verification policy.
- Successful state changes and audit events commit together.
- Audit append failure rolls back the state change.
- Failed attempts use the bounded failure-audit mechanism.
- No audit event contains credentials or secrets.

For Agent retirement and other multi-record transitions, verify that all affected records and corresponding audit events commit or roll back together.

## 13.6 — Restoration Gate

Using disposable test databases and control records:

- Restore a database containing historical Agent/Machine/Runtime records.
- Establish recovery-required state.
- Attempt Registry reads and writes before reconciliation.
- Verify the recovery gate prevents unauthorized access.
- Complete the approved recovery procedure.
- Verify the historical Registry records remain intact.
- Verify that restoration does not automatically establish Runtime authentication or connection state.

Do not modify the live database or real recovery control record.

## 13.7 — Frontend Tests

Verify:

- Agents navigation and selection.
- Agent list and empty state.
- Agent creation.
- Agent details.
- Runtime inventory.
- Runtime creation.
- Machine inventory.
- Machine creation.
- Runtime association.
- Reassignment.
- Historical association display.
- Lifecycle action confirmations.
- Error and unavailable states.
- Focus handling.
- Keyboard accessibility.
- No unauthenticated data exposure.
- No direct HTTP fallback.
- Existing Projects navigation remains intact.
- Existing Repo Account navigation remains intact.

## 13.8 — Regression Tests

Run the existing backend, frontend and relevant native test suites.

Verify that Pass 1 functionality remains intact:

- Owner authentication.
- Owner Session handling.
- Owner recovery gate.
- Application audit.
- Project registration.
- Repo Account administration.
- GitHub authorization.
- Protected credential handling.
- Backend readiness.
- Native HTTPS transport.

Do not claim that Pass 2 resolves the documented unexecuted Pass 1 physical deployment or coordinated PostgreSQL/OpenBao restoration tests.

Carry forward the actual evidence and limitations recorded in `agent-registry-pass1-preflight.md`.

## 13.9 — Migration Verification

Verify:

- Fresh database creation.
- Upgrade from the existing populated Pass 1 database.
- Exact Alembic head.
- Migration rollback behavior where supported.
- No rewriting of previous revisions.
- Existing Project and Repo Account data preserved.
- Registry FK and UUID correctness.
- Runtime database privileges.
- Restore-runbook table inventory updated.

# 14. Documentation

Update the relevant documentation as part of the same pass.

Expected changes include:

- Agent Registry domain documentation.
- Registry lifecycle documentation.
- RuntimeMachineAssociation semantics.
- Owner Registry API documentation.
- PostgreSQL schema and migration inventory.
- Owner-facing Registry UI documentation.
- Test and verification evidence.
- Roadmap Pass 2 completion/handoff status.

Update local AI contracts only where Pass 2 introduces new durable architectural conventions.

Do not duplicate Craig Architecture standards.

Do not change Specification v2.3 merely to document implementation details.

If implementation discovers an architectural conflict requiring a specification change, stop and bring it to Craig.

# 15. Deliverables and Pull Request

Deliver one coherent Pass 2 implementation branch and PR targeting `development`.

The PR must include:

1. Agent lifecycle domain implementation.
2. AgentRuntime domain implementation.
3. Machine domain implementation.
4. RuntimeMachineAssociation domain implementation.
5. Application-owned repository Protocols.
6. Validated service inputs and outputs.
7. Application services.
8. PostgreSQL ORM models and Alembic migration.
9. Database constraints and privileges.
10. Owner-authorized API.
11. Application audit integration.
12. Agent Registry frontend.
13. Machine and Runtime management UI.
14. Focused unit tests.
15. Actual PostgreSQL concurrency tests.
16. Frontend tests.
17. Existing workflow regression results.
18. Updated documentation.
19. Exact final commit SHA.
20. Explicit list of any acceptance checks not executed.

Push the branch and open the PR when implementation and independent review are ready.

Do not merge the PR.

# 16. Roles and Review

## Dot — Implementation Owner

Dot owns implementation.

Responsibilities:

- Implement the approved Pass 2 scope.
- Maintain cohesive domain boundaries.
- Implement services and repositories.
- Integrate Owner authentication and audit.
- Implement PostgreSQL persistence.
- Implement the Registry UI.
- Add focused and integration tests.
- Maintain documentation.
- Produce the PR and verification evidence.

## Codex — Lead Engineer and Independent Reviewer

Codex owns technical leadership and independent verification.

Responsibilities:

- Review lifecycle semantics.
- Review domain ownership.
- Review schema and foreign-key design.
- Review active Machine association uniqueness.
- Review concurrency and transaction behavior.
- Review Owner authorization integration.
- Review audit atomicity.
- Review recovery-gate integration.
- Review frontend/API consistency.
- Verify the actual final PR head.
- Identify any divergence from Specification v2.3.

Codex must inspect the actual implementation and transaction behavior, not merely the test results.

Codex must not independently approve its own implementation.

If Codex implements an explicitly delegated component, Dot or another independent reviewer must review that work.

## Craig — Project Owner

Craig retains:

- Architectural authority.
- Scope approval.
- Live operational authorization.
- Final acceptance.
- Merge authority.

# 17. Operational Authorization Boundaries

This prompt authorizes Pass 2 code implementation and disposable testing.

It does NOT authorize:

- Live database reset.
- Destructive modification of existing Projects or Repo Accounts.
- Live credential rotation.
- Live Owner recovery.
- Live Machine certificate provisioning.
- Caddy configuration cutover.
- Production deployment changes.
- Changes to existing PKI.
- Changes to OpenBao credentials.
- Live Runtime enrollment.
- Any actual Agent Runtime authentication.

Use disposable databases and test-owned data.

No live Machine discovery or registration is authorized.

Machine records created during testing must be test-owned.

Any permanent operational change requires separate Craig approval.

# 18. Completion Criteria

Pass 2 is complete only when:

1. Agent identity and lifecycle are implemented.
2. AgentRuntime identity and lifecycle are implemented.
3. Machine identity and lifecycle are implemented.
4. Historical RuntimeMachineAssociation is implemented.
5. PostgreSQL integrity and concurrency guarantees are demonstrated.
6. Owner authorization is enforced throughout the Registry API.
7. Application audit records commit atomically with state changes.
8. Owner-facing Agent and Machine management UI is functional.
9. Existing Workspace, Project and Repo Account workflows remain intact.
10. Recovery-required state continues blocking Registry access.
11. Migrations work against fresh and populated databases.
12. Required tests and documentation are complete.
13. Codex independently approves the exact final implementation head.
14. Craig accepts and merges the PR.

Do not mark Pass 2 complete merely because the four database tables exist.

The domain, services, Owner API, lifecycle behavior, UI and persistence integrity must work together.

# Final Instruction

Implement Pass 2 as a cohesive extension of the merged Pass 1 architecture.

Preserve all existing Owner authentication, authorization, audit and recovery guarantees.

Keep Agent, Runtime and Machine identities globally scoped and independent of Projects.

Treat Runtime-to-Machine association as an explicit, historically recorded Owner decision.

Do not confuse registration with enrollment, authentication or operational availability.

Do not prematurely implement Pass 3, Pass 4 or Pass 5 functionality.

**Dot implements. Codex leads and independently reviews. Craig retains final authority.**

After the Pass 2 PR is ready for Craig's review, stop. Do not begin Pass 3 without explicit authorization.
