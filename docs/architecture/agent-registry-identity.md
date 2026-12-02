# Lighthouse — Agent Registry & Identity Architecture Specification

**Version:** 2.3

**Status:** Architecture Approved — Implementation Pending

**Document Type:** Foundational Architecture Specification

**Project:** Lighthouse

**Repository:** https://github.com/craigholland/lighthouse

**Project Owner:** Craig

**Architecture Authority:** Craig Architecture

**Prerequisite:** PostgreSQL Infrastructure & Distributed Deployment Initiative — Complete

**Owner amendment, 2026-12-01:** Section 2.5 and its related acceptance/planning
requirements now preserve the current Windows workflow and treat Codex and Dot as
trusted local agents. Separate Windows accounts, logon sessions or hostile-process
containment are not deployment prerequisites. Owner authentication, application
authorization, audit and recovery remain required. Implementation remains pending.
Craig subsequently authorized Pass 1 code and disposable testing through the
[implementation handoff](../development/agent-registry-pass1-handoff.md); interactive
Windows Hello and live operational changes require separate approval.

---

# 1. Executive Summary

## 1.1 — Purpose

This document establishes the formal architecture for the Lighthouse Agent Registry and its associated identity, authentication, machine trust, Runtime lifecycle, presence, Owner authority and ProjectRole assignment capabilities.

The Agent Registry is the foundation upon which Lighthouse's original objective will be realized:

**Enabling multiple independently operating AI Agents to communicate, collaborate and coordinate their activities within shared Projects under the authority of a single human Owner.**

The Registry establishes trustworthy identities for participating Agents, their independently operating Runtime instances and the Machines hosting those Runtimes.

It also establishes the foundational relationships between Runtimes and ProjectRoles.

The architecture must support heterogeneous Agents operating across different:

- AI model providers.
- Model families.
- Execution frameworks.
- Operating systems.
- Physical and virtual Machines.
- Network locations.
- Execution environments.
- Integration mechanisms.

Lighthouse must not require all participating Agents to use the same LLM, framework, vendor or Runtime implementation.

## 1.2 — Architectural Philosophy

Lighthouse is not another AI Agent orchestration framework.

Traditional orchestration frameworks commonly own Agent execution, invoke models, manage internal context and coordinate task execution.

Lighthouse has a different responsibility.

It provides the deterministic identity, trust, authority and communication infrastructure that allows independently developed and independently operated Agents to function as a coordinated team.

The fundamental distinction is:

- **Agents reason and execute.**
- **Runtime Integrations provide connectivity to Agent execution environments.**
- **Lighthouse establishes identity, trust, authority and coordination.**
- **The human Owner retains ultimate authority.**

Lighthouse must never rely on an Agent's reasoning or self-reported intentions to enforce application security, authorization, assignment ownership or communication rules.

## 1.3 — Foundational Principles

The Agent Registry shall adhere to the following principles:

1. Stable global Agent identity.
2. Multiple independently operating Runtimes per Agent.
3. Runtime identity independent of execution process identity.
4. Explicit separation of Runtime and Runtime Session.
5. Explicit separation of Runtime, Connector and Agent execution context.
6. Owner-controlled registration and enrollment.
7. Independent Owner authentication and authority.
8. Protected Owner bootstrap and recovery.
9. Independent Runtime cryptographic authentication.
10. First-class Machine identity and trust.
11. Authenticated, expiring Runtime Sessions.
12. Deterministic Session replacement and fencing.
13. Dynamic Runtime presence.
14. Versioned capability manifests.
15. Strict separation between capabilities and permissions.
16. Explicit Owner-controlled ProjectRole assignments.
17. One active ProjectRole per Runtime globally.
18. Immutable historical assignment information.
19. Role-scoped operations bound to assignment identity.
20. Explicit suspension, retirement and restoration.
21. Deterministic recipient resolution.
22. No automatic Runtime or ProjectRole allocation.
23. Human intervention and oversight.
24. Attributable application audit history.
25. No automatic restoration of previously revoked authority.
26. Domain independence from infrastructure technologies.

---

# 2. Application Ownership and Authority

## 2.1 — Single-Owner Architecture

Lighthouse is a strictly single-owner application.

One human Owner controls the entire Lighthouse installation.

There is no requirement for:

- Multiple human accounts.
- Multiple organizations.
- Multi-tenant architecture.
- Tenant identifiers.
- Shared ownership.
- Tenant-level authorization.
- Separate human administrative domains.

All Agents, Machines, Projects, ProjectRoles, RoleAssignments and future communications belong to the single Lighthouse Owner.

The Owner has ultimate authority over:

- Agent registration.
- Runtime registration.
- Machine registration.
- Runtime enrollment.
- Machine association.
- ProjectRole assignment.
- Assignment reassignment.
- Agent and Runtime suspension.
- Agent and Runtime retirement.
- Machine suspension and retirement.
- Authentication revocation.
- Administrative recovery.
- Operational intervention.

Agent permissions do not supersede Owner authority.

## 2.2 — Explicit Owner Authentication

Owner authority must be established through an independently authenticated Owner identity.

Localhost access, Windows account ownership, mTLS Machine authentication, browser Origin validation and CSRF protection do not independently establish Owner authority.

A local process running under the Owner's Windows account is not automatically an authenticated Owner.

A valid Machine certificate does not establish Owner identity.

A valid Agent Runtime credential does not establish Owner identity.

The Owner must authenticate through a dedicated administrative authentication mechanism.

### 2.2.1 — Scope of Owner Authentication

The authenticated Owner security boundary applies to all Lighthouse administrative functionality, including existing functionality.

It is not restricted to the new Agent Registry.

| Area | Administrative operations |
|---|---|
| Agents | Registration, suspension, retirement and reactivation |
| Runtimes | Registration, enrollment authorization, migration, suspension and retirement |
| Machines | Registration, association, suspension, retirement and certificate management |
| ProjectRoles | Creation, configuration and administration |
| RoleAssignments | Assignment, reassignment and closure |
| Projects | Creation, modification, configuration and deletion where authorized |
| Repo Accounts | Registration, configuration and administration |
| GitHub | Authorization, reconnection and account administration |
| Credentials | Administrative provisioning, revocation and recovery |
| Infrastructure | Approved recovery and administrative operations |

Existing Project, Repo Account and GitHub administration must adopt the same Owner authentication model.

The existing localhost, Origin and CSRF protections remain useful supplementary controls, but are not substitutes for Owner authentication.

### 2.2.2 — Owner Authentication Requirements

- One permanent Owner identity for the Lighthouse installation.
- An authentication mechanism independent of Agent Runtime credentials.
- Explicit authenticated Owner Sessions.
- Appropriate Session expiration and revocation.
- Protection against replay.
- Appropriate CSRF protection.
- Fresh user verification for particularly consequential operations where appropriate.
- Secure credential storage.
- No automatic administrative trust based on localhost.
- No administrative privilege inherited by Agent Runtimes.
- No administrative privilege inferred from Machine identity.
- No mandatory commercial identity provider.

Potential authentication approaches include platform passkeys/WebAuthn and operating-system-protected authentication.

The exact protocol must be selected after technical investigation.

### 2.2.3 — Owner-Only Operations

The following operations require explicit Owner authorization:

- Create Agent.
- Retire or reactivate Agent.
- Create Runtime.
- Issue enrollment authorization.
- Authorize Runtime replacement.
- Register or retire Machine.
- Associate or migrate Runtime to Machine.
- Approve Runtime authentication-key replacement.
- Assign ProjectRole.
- Reassign ProjectRole.
- Close RoleAssignment.
- Suspend or restore Agent participation.
- Suspend or restore Runtime participation.
- Suspend or retire Machine.
- Revoke credentials.
- Authorize administrative recovery.

A Runtime cannot authorize these operations by presenting its own credentials.

A Runtime cannot obtain Owner authority by submitting an API request to localhost.

### 2.2.4 — Owner Authentication Is Not Multi-Tenancy

The Owner authentication mechanism establishes one administrative principal.

It does not introduce multiple users, organizations or tenants.

All administrative operations remain under the authority of the same human Owner.

## 2.3 — Owner Bootstrap

Owner authentication creates a potential circular dependency:

How does the Owner authenticate when no authenticated Owner exists?

The initial bootstrap process must explicitly solve this problem.

### Bootstrap requirements

1. A new Lighthouse installation begins in an uninitialized Owner state.
2. An explicitly authorized local bootstrap procedure establishes the initial Owner identity.
3. The Owner establishes the initial authenticator.
4. The bootstrap process verifies successful Owner authentication.
5. Bootstrap authorization is permanently disabled for ordinary use.
6. Subsequent administrative operations require normal Owner authentication.

Bootstrap must not be exposed as an unrestricted HTTP endpoint.

An ordinary localhost request must not be sufficient to initialize or replace the Owner.

### Bootstrap authorization

Use a protected bootstrap mechanism based on separately held recovery authority.

Potential mechanisms include:

- A high-entropy, one-time bootstrap credential.
- A locally controlled administrative bootstrap procedure requiring protected recovery material.
- An operating-system-protected administrative enrollment mechanism.

The exact mechanism must be technically evaluated.

Bootstrap material must:

- Be generated securely.
- Be delivered through a protected operator workflow.
- Never be committed to Git.
- Never be placed in ordinary environment files.
- Never be logged.
- Be invalidated after successful bootstrap.
- Remain separate from Agent Runtime credentials.

The bootstrap procedure must not be reusable as an ordinary administrative login mechanism.

## 2.4 — Owner Recovery

Owner recovery must work even when every registered Owner authenticator has been lost.

It must also work when a restored PostgreSQL backup predates the currently registered Owner credential.

The recovery mechanism cannot depend solely on an authenticated Owner Session.

### Recovery requirements

- A separately held recovery authority.
- Explicit recovery initiation.
- Strong verification.
- No ordinary HTTP-only recovery shortcut.
- No dependence on an existing Owner Session.
- One-time or otherwise tightly controlled recovery authorization.
- Invalidation of compromised or obsolete authenticators.
- Preservation of historical Owner identity.
- Creation of a new valid Owner authenticator.
- Audit recording.
- Recovery credential rotation or consumption.

The recovery mechanism must not be accessible merely because a caller can reach localhost.

The implementation must not make the OpenBao root token an Owner recovery credential.

Owner authentication recovery and OpenBao administrative recovery are separate procedures.

## 2.5 — Owner Authentication and Trusted Local Agents

Codex and Dot are trusted local development collaborators. The supported deployment
preserves Craig's current Windows account, interactive session, desktop applications,
browser/tool workflow and separately authorized development access.

Separate Windows accounts, logon sessions, desktops, machines or mandatory sandbox
migration are not required for Codex and Dot. Their Lighthouse/GitHub App identities,
credentials and checkouts remain distinct within the existing workflow.

### Application authority

Trusting local Agent processes does not grant them Owner authority through the
Lighthouse API. Owner administration still requires an independently authenticated
Owner Session and the applicable explicit authorization or fresh user verification.
Localhost access, a Windows username, a claimed identity, Runtime credentials and
Machine mTLS cannot substitute for that authentication.

The backend must validate current authority at consequential application boundaries.
Owner authentication, attributable audit, Session expiration/revocation, protected
bootstrap and independent lost-authenticator/restoration recovery remain required.

### Credential custody

Use native Owner authentication and credential custody to reduce accidental
exposure. A narrow native broker may hold Session credentials outside the WebView,
while the backend validates authenticated Sessions. Windows Hello/passkey user
verification remains an appropriate mechanism. Credentials must not enter Git,
ordinary logs, frontend storage or unrelated Agent instructions and messages.

Native memory custody, protected keys, TLS and API authentication do not establish
an OS isolation boundary against unrestricted code running with the Owner's local
privileges. This deployment does not promise to prevent a compromised local Agent
from using those privileges to inspect process memory, access permitted files or
bypass application controls through privileged host access.

### Threat model

| Threat | Expected protection or boundary |
|---|---|
| Localhost API caller without Owner authentication | Rejected, including when it forges Origin/CSRF or claims the Owner's identity |
| Agent Runtime with valid Runtime credentials | Cannot perform Owner-only API operations using those credentials |
| Remote Machine with valid mTLS | Cannot perform Owner-only API operations using Machine trust alone |
| Accidental credential exposure | Minimized through native custody, restricted outputs and secret-safe storage/logging |
| Trusted local Agent uses its existing Windows/file/process privileges | Those privileges are preserved; hostile-process containment is outside this deployment's guarantee |
| Stolen valid Owner credential | It may exercise its authority until invalidated; expiration, revocation, fresh verification and recovery limit the exposure |
| Compromised Owner/Agent desktop process or privileged host | Mitigation and documented limits; no claim that Lighthouse contains that process or fully protects a compromised host |

### Verification and future deployment choices

Acceptance must demonstrate Owner authentication, denial of Owner-only API calls
made with Agent/Runtime/Machine credentials, credential hygiene, audit and recovery
while Codex, Dot and Lighthouse use the current Windows workflow.

Do not require same-account Agent processes to fail OS file/memory/desktop access
tests, or require account/session migration before activation. Test-owned fixtures
must not inspect real Owner or Agent credentials.

Any future requirement for hostile-process containment or isolated deployment is
a separate Owner decision. It must not be silently reintroduced as a prerequisite
for this initiative.

---

# 3. Identity Architecture

Lighthouse distinguishes five primary concepts:

1. Agent.
2. Agent Runtime.
3. Runtime Integration/Connector.
4. Runtime Session.
5. Machine.

Owner identity is a separate administrative security principal.

These concepts must not be conflated.

## 3.1 — Agent

An Agent represents a globally registered logical participant in Lighthouse.

Examples:

- Codex.
- Dot.
- Claude.
- A locally hosted LLM-based Agent.
- A custom software-engineering Agent.
- A specialized research Agent.

An Agent is independent of:

- Any particular LLM.
- Any model provider.
- Any execution framework.
- Any Machine.
- Any Project.
- Any ProjectRole.
- Any individual Runtime.
- Any individual Runtime Session.

An Agent may own multiple independently operating Runtimes.

### Existing domain definition

The existing Agent domain object remains the authoritative starting point:

```python
@dataclass(frozen=True, slots=True)
class Agent:
    uid: UUID
    name: str
    description: str = ""
```

The existing semantics shall be preserved.

The revised architecture requires an Agent lifecycle state to be represented as a domain-owned business fact.

Whether lifecycle state is incorporated directly into the existing dataclass or represented through a cohesive lifecycle value object is an implementation design decision.

It must not exist solely in an ORM representation.

### Agent identity requirements

- Every Agent has a permanent UUID `uid`.
- Agent identity is globally scoped within the Lighthouse installation.
- Identity is immutable.
- Agent identity survives Runtime replacement and restart.
- Agent identity survives changes to underlying model providers.
- Agent identity is not a Machine identity.
- Agent identity is not a ProjectRole identity.
- Agent identity cannot be established merely by presenting its UUID.
- Agent registration requires Owner authorization.
- Agent retirement does not delete historical identity information.

An Agent does not automatically become operational merely because it has been registered.

It requires at least one appropriately enrolled and authorized Runtime.

## 3.2 — Agent Runtime

An Agent Runtime represents one independently operating execution responsibility belonging to a logical Agent.

A Runtime is the persistent execution endpoint through which an Agent participates in Lighthouse.

For example, a single Codex Agent might have:

- Lead Engineer Runtime.
- Technical Reviewer Runtime.
- Research Runtime.

These are three independently registered Runtime identities belonging to one logical Agent.

### Runtime responsibilities

A Runtime owns:

- UUID `uid`.
- Parent Agent UUID.
- Owner-defined name.
- Description.
- Runtime lifecycle state.
- Machine association.
- Authentication public-key registration.
- Capability manifest history.
- Runtime Session history.
- ProjectRole assignment history.

A Runtime does not own:

- Global Agent identity.
- Machine identity.
- Project identity.
- ProjectRole definitions.
- Application permission definitions.
- Other Runtime identities.

### Runtime identity requirements

- Each Runtime has an independently generated UUID `uid`.
- Each Runtime belongs to exactly one Agent.
- A Runtime cannot belong to multiple Agents.
- Runtime identity is independent of its Machine.
- Runtime identity is independent of its current Session.
- Runtime identity survives ordinary process restarts.
- Runtime identity survives approved Machine migration.
- A cloned Runtime on another Machine requires a new Runtime identity.
- A Runtime may have no active ProjectRole.
- A Runtime may have no active Session.
- A Runtime may have multiple historical Sessions.
- A Runtime may have multiple historical RoleAssignments.
- A Runtime may have no more than one active RoleAssignment globally.

The Owner determines how many Runtimes an Agent should have and what responsibilities they perform.

Lighthouse does not automatically create Runtimes based on load, capabilities or availability.

## 3.3 — Runtime Integration / Connector

A Runtime requires an actual mechanism through which Lighthouse communicates with the intended Agent execution environment.

This mechanism is called the **Runtime Integration**, or **Connector**.

The Connector may be:

1. A native component of the Agent host application.
2. A dedicated worker operating as part of the Agent's execution environment.
3. A trusted local integration process acting on behalf of the Agent.
4. An independently implemented adapter interfacing with a third-party Agent framework.

Lighthouse must not assume that Codex, Claude, Dot or another Agent is itself a standalone network service.

### 3.3.1 — Conceptual Relationship

```text
Agent: Codex
    |
    +--- Runtime: Lead Engineer
    |       |
    |       +--- Runtime Integration
    |       |       |
    |       |       +--- Connector process
    |       |
    |       +--- Agent execution context
    |               |
    |               +--- Codex application/worker
    |
    +--- Runtime: Technical Reviewer
            |
            +--- Runtime Integration
            |       |
            |       +--- Connector process
            |
            +--- Agent execution context
```

This is conceptual architecture, not a requirement that every implementation use two separate operating-system processes.

A native Agent implementation may combine Connector and Agent execution in one process.

Another Agent may require a separate Connector and worker.

### 3.3.2 — Connector Responsibilities

A Connector is responsible for interfacing with Lighthouse and the intended Agent execution environment.

Potential responsibilities:

- Runtime authentication.
- Runtime Session maintenance.
- Heartbeat transmission.
- Capability manifest reporting.
- Operational state reporting.
- Receiving authorized work when the Communication Core exists.
- Delivering requests into the Agent execution context.
- Reporting execution outcomes.
- Reporting Agent-context availability.
- Translating between Lighthouse contracts and provider-specific interfaces.

A Connector does not independently own the logical Agent identity.

A Connector does not independently grant ProjectRole permissions.

A Connector cannot claim Owner authority.

### 3.3.3 — Connector Identity

The Connector is an implementation/integration boundary, not automatically another globally registered Agent.

It may have:

- Adapter name.
- Adapter version.
- Environment identity.
- Configuration fingerprint.
- Health state.
- Operational diagnostics.

These values support capability verification and troubleshooting.

They do not replace Agent or Runtime identity.

### 3.3.4 — Connector Trust Limitations

Authentication proves that a process possesses an authorized Runtime credential.

It does not cryptographically prove that a particular LLM or human-facing application is genuinely executing behind that process.

Likewise, a Connector can remain healthy while the intended Agent context is:

- Stopped.
- Disconnected.
- Waiting for user input.
- Blocked.
- Busy.
- Unavailable through its provider.
- Unable to accept new work.

Lighthouse must not interpret Connector health as proof of Agent availability.

The Registry shall distinguish:

- Connector connectivity.
- Agent execution-context availability.
- Runtime operational state.

A Connector heartbeat proves Connector presence, not necessarily Agent presence.

### 3.3.5 — Real Integration Acceptance

The Registry implementation must eventually demonstrate at least one actual intended Agent integration, not merely a synthetic Connector.

The initial acceptance should use an actual Owner-selected Agent integration such as Codex or Dot.

The acceptance must establish:

- Connector authentication.
- Runtime identity.
- Session creation.
- Heartbeat.
- Agent-context availability reporting.
- Runtime operational state reporting.
- Connector failure.
- Agent-context failure or unavailability.

Messaging and actual Work Assignment execution remain Communication Core responsibilities.

## 3.4 — Runtime Session

A Runtime Session represents one authenticated execution instance of a persistent Agent Runtime.

A Runtime may restart many times without acquiring a new permanent Runtime identity.

Each successfully authenticated execution establishes a new Session.

### Runtime Session requirements

- Independently generated UUID `uid`.
- Parent Runtime UUID.
- Associated Machine UUID.
- Authentication key identity.
- Fencing token.
- Session creation timestamp.
- Lease expiration timestamp.
- Last accepted heartbeat timestamp.
- Session lifecycle state.
- Termination information.

A Runtime Session is temporary.

It must never be treated as a permanent Agent or Runtime identity.

### 3.4.1 — One Active Session Rule

A Runtime may have no more than one active authenticated Runtime Session at any time.

This is an application invariant and must also be enforced through PostgreSQL integrity constraints.

### 3.4.2 — Unsolicited Second Session

An unsolicited second Session authentication attempt must be rejected while a valid Session exists.

Lighthouse must not automatically replace an active Session merely because another process presents valid Runtime credentials.

| Situation | Behavior |
|---|---|
| No active Session | Permit authenticated Session creation |
| Valid Session exists | Reject unsolicited second Session |
| Existing Session expired | Permit normal recovery |
| Existing Session explicitly terminated | Permit new Session |
| Owner authorizes replacement | Invalidate old Session and establish new one |
| Runtime key revoked | Reject authentication |
| Runtime suspended | Reject authentication |
| Agent suspended | Reject all associated Runtime authentication |

### 3.4.3 — Session Creation Idempotency

Session establishment must support authenticated recovery from uncertain outcomes.

Consider:

1. Runtime authenticates.
2. Lighthouse creates a Session.
3. PostgreSQL transaction commits.
4. Response is lost.
5. Runtime retries the same authentication operation.

The retry must not be treated as a competing Session request.

Introduce a durable authentication operation identifier.

The authentication operation shall be associated with:

- Runtime UUID.
- Authentication operation UUID.
- Registered public-key identity.
- Challenge identity.
- Resulting Session UUID.
- Operation outcome.

A retry of the same authenticated operation may recover its original result without creating a new Session.

A different execution requesting another Session remains subject to the second-Session rejection rule.

Recovery must not permit a different public key or Runtime to reuse an earlier authentication operation.

### 3.4.4 — Session Replacement

Session replacement requires an explicit, authorized operation.

It must:

1. Validate the replacement request.
2. Establish the intended replacement execution.
3. Invalidate the previous Session.
4. Advance the fencing token.
5. Establish the new Session.
6. Record the replacement.
7. Ensure stale Sessions cannot perform subsequent authorized Lighthouse operations.

If the replacement succeeds but its response is lost, the same authenticated operation must be recoverable without creating another replacement Session.

### 3.4.5 — Fencing

Use monotonically increasing fencing tokens or an equivalent mechanism.

A stale Session must not be able to:

- Renew its lease.
- Change Runtime operational state.
- Submit authorized operations.
- Acknowledge work.
- Perform role-scoped operations.
- Exercise authority reserved for the current Session.

Session fencing establishes which Session Lighthouse currently accepts.

It does not prevent a stale process from continuing independent external work using credentials or capabilities outside Lighthouse's control.

Lighthouse must not claim that Session fencing physically terminates an old process.

## 3.5 — Machine

A Machine represents a registered physical or virtual host capable of executing Agent Runtimes.

Examples:

- KEVEN.
- A second Windows workstation.
- A Linux workstation.
- A dedicated Linux server.
- An authorized virtual machine.

A Machine may host multiple Runtimes belonging to different Agents.

### Machine responsibilities

A Machine owns:

- UUID `uid`.
- Owner-defined name.
- Description.
- Operating-system metadata.
- Machine lifecycle state.
- Certificate association metadata.
- Registration timestamp.
- Retirement timestamp.

Machine identity is independent of Agent identity.

A Machine does not automatically own or authorize every process running on it.

### Machine association rules

- A Runtime may be associated with only one active Machine at a time.
- A Machine may host multiple Runtimes.
- Machine registration requires Owner authorization.
- Machine association is explicitly authorized by the Owner.
- Runtime-to-Machine associations are historically recorded.
- Machine suspension affects associated Runtime participation.
- Machine retirement does not delete Runtime identities.
- Machine retirement does not delete Agent identities.

A Machine becoming temporarily unreachable does not automatically constitute retirement.

---

# 4. Identity and Authority Relationships

The conceptual relationships are:

```mermaid
erDiagram
    OWNER ||--o{ AGENT : authorizes
    OWNER ||--o{ MACHINE : authorizes
    AGENT ||--o{ AGENT_RUNTIME : owns
    AGENT_RUNTIME ||--o{ RUNTIME_SESSION : establishes
    AGENT_RUNTIME ||--o{ RUNTIME_INTEGRATION : uses
    MACHINE ||--o{ RUNTIME_MACHINE_ASSOCIATION : hosts
    AGENT_RUNTIME ||--o{ RUNTIME_MACHINE_ASSOCIATION : uses
    MACHINE ||--o{ MACHINE_CERTIFICATE : authenticates
    AGENT_RUNTIME ||--o{ RUNTIME_CAPABILITY_REVISION : declares
    AGENT ||--o{ AGENT_CAPABILITY_REVISION : declares
    PROJECT ||--o{ PROJECT_ROLE : defines
    AGENT_RUNTIME ||--o{ ROLE_ASSIGNMENT : occupies
    PROJECT_ROLE ||--o{ ROLE_ASSIGNMENT : receives
```

Owner is an administrative security principal, not a tenant or an additional human-user entity.

This is a conceptual relationship diagram, not an approved physical PostgreSQL schema.

---

# 5. Owner-Controlled Registration and Enrollment

## 5.1 — Agent Registration

Only the authenticated human Owner may initiate Agent registration.

Agents cannot independently establish trusted global identities.

The Owner initiates registration through the Lighthouse desktop application.

The initial workflow:

1. Owner authenticates.
2. Owner selects Add Agent.
3. Owner supplies Agent name and description.
4. Lighthouse generates the permanent Agent UUID.
5. Lighthouse establishes the initial registration state.
6. Owner creates one or more Runtime definitions.
7. Lighthouse generates a one-use enrollment authorization for each intended Runtime.

Agent registration and Runtime enrollment are distinct operations.

A logical Agent can exist before any Runtime has successfully enrolled.

## 5.2 — Runtime Registration

The Owner explicitly creates each Runtime.

The Owner specifies:

- Parent Agent.
- Runtime name.
- Description.
- Intended execution responsibility.
- Initial Machine association or enrollment target.
- Intended ProjectRole assignment, if appropriate.

Runtime creation does not automatically grant a ProjectRole.

A Runtime may exist in an unassigned state.

## 5.3 — One-Time Enrollment Credential

Lighthouse generates a separate, cryptographically random enrollment credential.

The credential is not the permanent Agent UUID or Runtime UUID.

Its purpose is to authorize exactly one specific enrollment operation.

Requirements:

- Cryptographically secure randomness.
- Unpredictable value.
- Single use.
- Short configurable expiry.
- Bound to one Runtime and enrollment operation.
- Stored as a secure hash in PostgreSQL.
- Never stored in plaintext.
- Never logged.
- Never reused.
- Invalidated after successful consumption.
- Invalidated after expiration or revocation.

A 15-minute lifetime is the approved initial proposal, subject to security validation.

Use sufficient entropy that offline guessing is impractical.

## 5.4 — Enrollment Protocol

The approved enrollment approach combines Owner-authorized enrollment with Runtime-owned cryptographic identity.

The Owner supplies the enrollment credential and Lighthouse address to the Runtime.

The Runtime generates its own key pair and protects the private key locally.

It submits the enrollment credential and public key to Lighthouse.

Lighthouse validates and atomically consumes the enrollment credential while establishing the Runtime's registered public key.

The Runtime subsequently proves possession of the private key.

The exact protocol and request sequence remain subject to technical specification.

### Enrollment idempotency

Enrollment retries must be safe for the same Runtime and public key.

A consumed credential must never authorize a different public key or Runtime.

If enrollment succeeds but its confirmation response is lost, Lighthouse must provide a secure recovery or status-verification procedure.

It must not require the Owner to blindly create another Agent or repeatedly consume enrollment credentials.

---

# 6. Runtime Cryptographic Identity

## 6.1 — Key Ownership

Each Runtime owns its own cryptographic key pair.

- Private key remains on the Runtime's Machine.
- Public key is registered with Lighthouse.
- Private key is never transmitted to Lighthouse.
- Private key is never stored in PostgreSQL.
- Private key is not shared with other Runtimes.
- Key identity is independent of Agent identity.

Multiple Runtimes on the same Machine must have independent key pairs.

Use Machine-native protected credential/key facilities where appropriate.

| Platform | Preferred storage |
|---|---|
| Windows | CNG-backed non-exportable key where supported; protected Windows credential storage |
| macOS | Keychain/Secure Enclave where supported |
| Linux desktop | Secret Service or protected local key storage |
| Headless Linux | Protected filesystem-backed or hardware-backed storage where available |

Python keyring may be an optional supporting library.

It is not a mandatory cross-platform Runtime architecture.

The implementation must distinguish password storage from cryptographic signing capability.

A generic password-store API must not be assumed to provide private-key signing operations.

## 6.2 — Authentication

Runtime authentication shall use cryptographic proof of possession.

A reusable private key or permanent bearer secret must not be transmitted with each request.

Use a well-established challenge-response or signed-token protocol.

The implementation must establish:

- Freshness.
- Challenge expiration.
- Nonce uniqueness.
- Audience validation.
- Signature verification.
- Algorithm restrictions.
- Replay prevention.
- Key revocation.
- Session establishment.
- Session fencing.

Do not invent a custom cryptographic protocol.

## 6.3 — Key Rotation

Key rotation must use the same authoritative preparation and activation contract defined in Section 8.

This applies both to:

- Same-Machine key rotation.
- Cross-Machine Runtime migration.

A Runtime Session must retain the identity of the authentication key under which it was established.

Authorization must validate that specific key remains authorized.

It must not merely check whether the Runtime has some currently valid key.

When a key is revoked, Sessions authenticated under that key must lose authority according to the atomic activation contract.

Historical key and Session records remain preserved.

---

# 7. Machine Trust and Certificate Architecture

## 7.1 — Machine Authentication

The completed infrastructure provides:

- Caddy reverse proxy.
- HTTPS.
- Owner-controlled client certificate authority.
- Individual client certificates.
- Certificate allowlist.
- Individual certificate revocation.

mTLS establishes the identity of an authorized Machine at the network boundary.

However:

**A valid Machine certificate does not establish an Agent or Runtime identity.**

The backend must independently establish the relationship between:

- Authenticated Machine.
- Registered Runtime.
- Registered Agent.
- Current Runtime Session.

## 7.2 — Certificate Responsibilities

Domain responsibilities:

- Machine identity.
- Certificate association metadata.
- Certificate lifecycle state.
- Certificate fingerprint.
- Issuance and expiration metadata.

Infrastructure responsibilities:

- X.509 parsing.
- Chain verification.
- Key usage and EKU verification.
- Fingerprint calculation.
- Cryptographic validation.
- Private-key handling.
- Certificate provisioning.

Caddy responsibilities:

- TLS termination.
- Client certificate chain verification.
- Leaf allowlist enforcement.
- Network admission.
- Certificate-based connection rejection.

Application services remain responsible for resolving authenticated Machine identity against Lighthouse's registered Machine.

## 7.3 — Trusted Machine Identity Propagation

Caddy terminates mTLS. Therefore, the backend requires an explicit trusted mechanism for receiving the verified certificate-derived Machine identity.

The following is prohibited:

- Accepting a caller-supplied `machine_uid` as proof of identity.
- Trusting arbitrary HTTP identity headers.
- Treating an IP address as Machine identity.
- Treating localhost as proof of Owner or Machine identity.
- Trusting a certificate fingerprint supplied by an unauthenticated client.

### Required trust chain

1. Caddy verifies the client certificate.
2. Caddy derives the certificate fingerprint from the verified connection.
3. Caddy removes caller-supplied identity headers.
4. Caddy forwards a trusted identity assertion to the backend.
5. The backend accepts that assertion only through an authenticated Caddy-to-backend connection.
6. The backend verifies the identity assertion and resolves the fingerprint against current Machine registration and authorization state.

The Caddy-to-backend connection must itself be authenticated.

A dedicated internal mTLS relationship or an equivalently strong authenticated proxy boundary is required.

### Direct backend access

The backend retains its existing loopback endpoint for native desktop administration.

Direct loopback requests must not be allowed to forge a remote Machine identity.

Machine identity assertions are trusted only when they originate through the explicitly authenticated proxy boundary.

## 7.4 — Runtime API and Owner Administration Separation

The future API must distinguish:

- Owner administrative operations.
- Machine-authenticated Runtime operations.
- Runtime-authenticated operations.
- Publicly available sanitized health operations.

Caddy mTLS provides Machine admission.

Runtime authentication provides Runtime identity.

Owner authentication provides administrative authority.

No one credential substitutes for another.

## 7.5 — Certificate Storage

PostgreSQL may store:

- Certificate UUID.
- Machine UUID.
- Fingerprint.
- Serial number.
- Issuer metadata.
- Validity period.
- Revocation status.
- Registration timestamps.

PostgreSQL shall never store:

- CA private keys.
- Machine private keys.
- Runtime private keys.

Caddy shall not receive CA signing private keys.

Machine certificates and private keys remain independently managed.

## 7.6 — Certificate Revocation and Application Suspension

Certificate revocation and application-level Machine authorization are complementary.

Removing a certificate from Caddy's allowlist prevents subsequent TLS connections after successful configuration reload.

It does not necessarily terminate every already-established TLS connection.

Therefore:

- Machine suspension must immediately invalidate or deny its existing Runtime Sessions.
- Backend authorization must consult current Machine state at consequential operation boundaries.
- Caddy allowlist updates must follow the corresponding Owner-authorized revocation.
- Caddy configuration reload must be validated.
- A failed Caddy reload must not restore application participation.
- The application must fail closed while network-level revocation is incomplete.

A certificate's presence in the Caddy allowlist does not override Machine suspension in PostgreSQL.

## 7.7 — Machine Migration

A Runtime moving to another Machine retains its permanent Runtime UUID.

The Owner authorizes migration.

The migration procedure is defined in Section 8.

A cloned Runtime on another Machine requires a new Runtime identity and independent enrollment.

---

# 8. Runtime Migration and Key Rotation

## 8.1 — Unified Activation Contract

Runtime migration and authentication-key rotation share one authoritative preparation and activation contract.

This contract prevents overlapping operational authority and ensures consistent recovery behavior.

The process has two distinct phases.

The old key, Session and Machine association remain authoritative until successful activation.

The destination or replacement key must not receive operational authority merely because preparation succeeded.

## 8.2 — Phase 1: Preparation

Preparation may include:

- Registering or verifying a destination Machine.
- Generating new Runtime key material.
- Registering candidate public-key material.
- Verifying proof of possession.
- Validating destination Machine trust.
- Validating the Runtime's current state.
- Creating a durable operation record.
- Recording the intended key/Machine transition.

Candidate credentials remain non-authoritative.

Existing authority remains unchanged.

For same-Machine key rotation, the Machine association remains unchanged.

For Machine migration, the destination association is prepared but not activated.

## 8.3 — Phase 2: Atomic Activation

Activation is performed within one PostgreSQL transaction.

Required postconditions:

1. Owner authorization is validated.
2. The Runtime and relevant migration/key records are serialized.
3. The destination or replacement key has been verified.
4. The new key becomes authoritative.
5. The new Machine association becomes authoritative where applicable.
6. Existing Sessions authenticated under the old key are invalidated.
7. The fencing token advances.
8. The old key is revoked.
9. The previous Machine association is closed where applicable.
10. Migration or rotation is recorded as complete.
11. The application audit record is committed with the state change.

The implementation may close the previous Machine association before activating the new association within the transaction.

It must not assume that database transaction atomicity automatically defers unique-constraint checking.

The final committed state must contain only the intended authoritative association and key.

The destination must not exercise Runtime authority before activation.

The old Runtime must not exercise authority after activation.

## 8.4 — Lost Activation Response

If the activation transaction commits but the response is lost:

- The Owner can query the durable operation.
- Current PostgreSQL association identifies the authoritative Machine.
- Current key status identifies the authoritative authentication key.
- Old Sessions remain invalid.
- The operation is not blindly repeated.

A durable operation identifier and explicit state must support safe recovery.

If transaction outcome is uncertain, the implementation must query authoritative PostgreSQL state before attempting another activation.

## 8.5 — Forced Migration

If the old Machine is unavailable or compromised:

- The Owner may authorize forced migration.
- Old key authority is revoked.
- Old Sessions are invalidated.
- The destination undergoes independent verification.
- The migration operation records the forced-recovery reason.

The system must not assume that the old process physically stopped.

It can guarantee only that Lighthouse rejects operations from the obsolete identity and Session.

---

# 9. Capability Architecture

## 9.1 — Capabilities Versus Permissions

Capabilities describe what an Agent or Runtime claims it can technically do.

Permissions describe what Lighthouse authorizes it to do.

An Agent's declared capabilities never automatically grant Lighthouse permissions.

## 9.2 — Agent-Level Manifest

The logical Agent may maintain a general capability manifest.

Examples:

- Software engineering.
- Research.
- Documentation.
- Data analysis.
- Technical review.
- Planning.

These are descriptive declarations.

They do not establish that a specific Runtime can perform every associated operation.

## 9.3 — Runtime-Level Manifest

Each Runtime maintains its own operational capability manifest.

Examples:

- Receive assignments.
- Initiate messages.
- Reply to messages.
- Acknowledge receipt.
- Consume structured context references.
- Operate asynchronously.
- Submit structured results.

The exact capability vocabulary will be established by the Communication Core and adapter specifications.

## 9.4 — Versioned Manifests

Capability manifests are versioned.

Each revision is immutable.

A new declaration creates a new revision.

Previous versions remain available for historical reference.

Manifest changes do not:

- Change Agent identity.
- Change Runtime identity.
- Automatically create a Runtime Session.
- Modify ProjectRole assignments.
- Grant permissions.
- Automatically authorize new operations.

The manifest format version and communication protocol version are separate concepts.

## 9.5 — Declared Versus Verified Capabilities

Lighthouse distinguishes:

1. Declared capabilities.
2. Verified capabilities.
3. Unsupported or unverified capabilities.

Verification records identify:

- Agent UUID.
- Runtime UUID where applicable.
- Capability.
- Manifest revision.
- Verification result.
- Verification method.
- Adapter identity.
- Adapter version.
- Relevant environment/configuration identity.
- Evidence reference.
- Verifying authority.
- Verification timestamp.

A capability may be declared without being verified.

A verification failure must not silently delete the declaration.

An adapter-generated capability must identify the adapter as its implementation source.

An adapter-generated acknowledgement must not be represented as an Agent-confirmed acknowledgement.

## 9.6 — Verification Freshness

A capability verification applies to the specific manifest and integration environment against which it was performed.

A materially changed adapter, version or execution environment may render previous verification evidence stale.

Historical evidence remains preserved.

Current applicability is determined separately.

## 9.7 — Capability Security

Capabilities do not authorize operations.

A Runtime may declare that it can modify GitHub repositories.

That does not grant it permission to modify a particular Project.

Lighthouse permissions remain independently defined and enforced.

External provider permissions remain subject to the provider's own security model.

---

# 10. Runtime Presence and Session Management

## 10.1 — Three Independent Runtime State Dimensions

Runtime connection state, operational state and work-assignment state remain independent.

### Connection State

Authoritatively determined by Lighthouse.

| State | Meaning |
|---|---|
| Connected | Current authenticated Session with valid lease |
| Disconnected | No valid active Session |
| Session expired | Previously authenticated Session lease expired |

### Operational State

Reported by the Runtime Integration and validated by Lighthouse.

| State | Meaning |
|---|---|
| Idle | Not currently executing a Work Assignment |
| Busy | Executing a Work Assignment |
| Awaiting input | Requires information or intervention |
| Paused | Execution is temporarily paused |
| Draining | Finishing current work but accepting no new Work Assignments |

Connector health and Agent execution-context availability are separate observations.

A connected Connector may report that its intended Agent context is unavailable.

A Runtime cannot establish its own connection validity merely by reporting Connected.

### Work Assignment State

Managed by the future Communication Core/Work Assignment subsystem.

Initial concepts include:

- Assigned.
- Acknowledged.
- In progress.
- Blocked.
- Completed.
- Failed.
- Cancelled.

Work Assignment state does not determine Session validity.

## 10.2 — Heartbeat and Lease

Authenticated Runtimes periodically communicate their presence.

Initial operating parameters:

| Parameter | Initial value |
|---|---:|
| Heartbeat interval | 15 seconds |
| Session lease | 60 seconds |
| Missed heartbeat threshold | 4 |
| Maximum busy duration | No fixed limit |

The lease duration is the authoritative validity boundary.

The missed-heartbeat threshold may support diagnostics and operational alerts but does not create a second Session expiration rule.

A Runtime may remain Busy for 45 minutes or several hours.

It remains connected provided its authenticated Session continues renewing its lease.

A Connector heartbeat proves Connector connectivity, not Agent execution-context availability or Work Assignment progress.

## 10.3 — Authoritative Lease Rule

A Session is valid only when:

- Its persisted state is active.
- Its lease has not expired according to fresh PostgreSQL database time.
- Its fencing token is current.
- Its authentication key remains authorized.
- Its Runtime remains authorized.
- Its Machine association remains authorized.
- Its parent Agent and Runtime are not suspended or retired.
- Its associated Machine is not suspended or retired.

PostgreSQL database time is authoritative for lease validity.

The implementation must avoid relying on unsynchronized Machine clocks for authorization decisions.

## 10.4 — PostgreSQL Time and Serialization

The implementation must account for PostgreSQL's different time functions.

In particular:

- `now()` represents transaction-start time.
- `clock_timestamp()` represents actual current wall-clock time.

A transaction may start before lease expiration, wait for a lock and resume after expiration.

Using a transaction-start timestamp after the wait could incorrectly renew an expired Session.

Therefore:

1. Acquire the relevant serialization lock.
2. Obtain a fresh database timestamp after acquiring the lock.
3. Evaluate lease expiration.
4. Perform the authorized transition.
5. Commit.

The implementation must test expiration during lock contention.

Do not use time-dependent partial-index predicates.

PostgreSQL must enforce one active Session per Runtime through stable persisted state and appropriate constraints.

## 10.5 — Heartbeat Processing

Heartbeat processing must:

- Authenticate the current Session.
- Validate its fencing token.
- Verify the Runtime and Machine remain authorized.
- Verify the Session has not expired.
- Renew the lease through a bounded database operation.
- Record the last accepted heartbeat.
- Reject stale Sessions.
- Avoid unbounded database write activity.

No Redis service or additional presence database is required initially.

PostgreSQL remains the authoritative presence and lease store.

## 10.6 — Runtime Operational State

Runtime operational state is reported through the authenticated Runtime Integration.

Lighthouse validates permitted transitions.

A Runtime cannot change its ProjectRole or permissions through a status update.

A heartbeat does not establish task progress.

Lighthouse must not assume that a Runtime is making useful progress merely because its Connector continues communicating.

## 10.7 — Draining

Draining means:

- Finish existing Work Assignments.
- Accept no new Work Assignments.
- Retain current ProjectRole occupancy.
- Retain valid Session connectivity while allowed.
- Report the draining state.
- Permit explicit Owner intervention.

Draining does not close a RoleAssignment.

## 10.8 — Suspension

Suspension prohibits further authorized Runtime participation.

Suspension is different from unavailability.

A suspended Runtime:

- Cannot accept new work.
- Cannot perform role-scoped operations.
- Has its active Session invalidated.
- Retains its open RoleAssignment.
- Continues to reserve its Runtime assignment slot.
- Continues to reserve its ProjectRole occupancy.
- Cannot exercise the assignment while suspended.

**Suspension does not release RoleAssignment occupancy.**

Only explicit RoleAssignment closure or reassignment releases the reservation.

The same principle applies when an Agent or Machine is suspended.

## 10.9 — Presence Does Not Guarantee Progress

A connected, busy Runtime may still be:

- Stalled.
- Waiting on an external provider.
- Waiting for human input.
- Repeating an ineffective operation.
- Unable to make useful progress.

The future Coordination subsystem may introduce Work Assignment deadlines, progress checks, communication budgets and escalation thresholds.

Those are separate from Session presence.

---

# 11. ProjectRole Assignment Architecture

## 11.1 — Existing ProjectRole

The existing ProjectRole domain concept remains authoritative.

It is a Project-scoped definition of responsibilities and permissions.

```python
@dataclass(frozen=True, slots=True)
class ProjectRole:
    uid: UUID
    project_uid: UUID
    name: str
    description: str
    responsibilities: tuple[str, ...] = ()
    permissions: frozenset[Permission] = frozenset()
```

ProjectRole remains independent of Agent and Runtime identity.

## 11.2 — Runtime-Specific Role Assignment

The Owner assigns an individual Agent Runtime to a ProjectRole.

Lighthouse does not determine which Runtime should occupy a role based on:

- Availability.
- Workload.
- Model provider.
- Capabilities.
- Performance.
- Previous activity.
- Agent preference.

The Owner makes the assignment decision.

Lighthouse validates and enforces it.

## 11.3 — One Active RoleAssignment Per Runtime

A Runtime may occupy no more than one active ProjectRole across the entire Lighthouse installation.

This is a global restriction.

A Runtime cannot simultaneously occupy different roles in different Projects.

The restriction is intentional.

The Owner prefers clear separation of responsibility over the additional flexibility of assigning one execution instance to multiple roles.

## 11.4 — One Active Runtime Per ProjectRole

A ProjectRole may have no more than one active Runtime occupant.

A ProjectRole without an active Runtime remains valid but unoccupied.

Multiple Runtimes cannot simultaneously occupy the same ProjectRole.

## 11.5 — RoleAssignment Identity

Every ProjectRole assignment is an independently identifiable historical record.

The domain concept shall be named `RoleAssignment`.

It must not be confused with a Work Assignment.

A RoleAssignment contains:

- UUID `uid`.
- Runtime UUID.
- ProjectRole UUID.
- Start timestamp.
- End timestamp.
- Assignment lifecycle state.
- Owner authorization provenance.
- Closure reason.
- Reassignment reference where appropriate.

The exact representation of Owner authorization provenance is an implementation design decision, but the authorization must be independently verifiable.

## 11.6 — Historical Immutability

Historical RoleAssignment information is preserved.

Immutability means:

- Assignment identity is immutable.
- Assigned Runtime identity is immutable.
- ProjectRole identity is immutable.
- Original start timestamp is immutable.
- An open assignment may undergo one authorized closure transition.
- Closure records its end timestamp, reason and authorizing Owner operation.
- A closed assignment cannot be reopened or modified.
- Reassignment creates a new RoleAssignment record.
- Historical records cannot be deleted through ordinary application operations.

Assignment closure and reassignment must generate attributable audit events.

## 11.7 — Suspension and RoleAssignment Reservation

Suspension preserves the open RoleAssignment.

An open RoleAssignment remains open and continues reserving:

- The Runtime's single assignment slot.
- The ProjectRole's single occupancy slot.

Suspension changes whether that assignment may be exercised.

It does not change the assignment's historical occupancy.

Reactivation does not require creating a new RoleAssignment solely because the Runtime was suspended and subsequently restored.

The Owner must explicitly restore participation.

## 11.8 — Atomic Reassignment

Reassignment must:

1. Authenticate the Owner.
2. Validate the new Runtime.
3. Validate the target ProjectRole.
4. Verify the new Runtime is eligible.
5. Lock the relevant Runtime and ProjectRole state.
6. Close the previous RoleAssignment.
7. Create the new RoleAssignment.
8. Record the application audit event.
9. Commit all three changes together.

**The audit event must be recorded before the database transaction commits.**

The previous assignment closure, new assignment creation and corresponding audit event must form one atomic transaction.

If any operation fails, all three changes must roll back.

It must be impossible to commit a successful reassignment without its corresponding application audit event.

The database must enforce the active-assignment invariants.

Suitable partial unique indexes are an expected implementation candidate.

The implementation must order SQL operations to satisfy immediate uniqueness constraints.

Transaction atomicity must not be confused with deferred constraint checking.

The final committed state must contain exactly the intended assignment.

Concurrent assignment attempts must not produce multiple active occupants.

## 11.9 — Role Assignment Versus Work Assignment

These are distinct concepts.

**RoleAssignment** establishes which Runtime occupies a ProjectRole.

**WorkAssignment** represents a particular unit of work allocated to a Runtime through its ProjectRole.

For example:

- Dot occupies the Implementation Engineer ProjectRole.
- Dot is Idle because it has no current work.
- Codex sends Dot a Work Assignment.
- Dot acknowledges and begins work.
- Dot completes the work.
- Dot remains the Implementation Engineer.

Completing work does not close its RoleAssignment.

Draining prevents new Work Assignments without relinquishing the existing RoleAssignment.

The Work Assignment entity and lifecycle belong to the future Communication Core/Coordination architecture.

## 11.10 — Role-Scoped Authorization

Every consequential role-scoped operation must be bound to the exact active `RoleAssignment.uid` under which it was authorized.

A valid Runtime Session alone is insufficient.

At the consequential operation boundary, Lighthouse must revalidate:

- Current Runtime Session.
- Current fencing token.
- Authentication key identity and authorization.
- Current Machine authorization.
- Current Agent and Runtime lifecycle.
- Exact RoleAssignment identity.
- RoleAssignment open state.
- Runtime ownership of the RoleAssignment.
- ProjectRole ownership by the expected Project.
- Required permissions.

If the Owner reassigns the ProjectRole, the previous RoleAssignment UUID is no longer valid for new consequential operations.

This rule must eventually apply to:

- Message delivery.
- Message acknowledgement.
- Work Assignment transitions.
- Project-scoped operations.
- Other role-authorized actions.

The Registry establishes the contract without implementing the Communication Core.

---

# 12. Agent, Runtime and Machine Lifecycle

Lifecycle status is a domain-owned business fact.

It must not exist solely in SQLAlchemy records.

The exact representation may be an enum, value object or cohesive lifecycle model, provided it remains part of the native domain.

## 12.1 — Agent Lifecycle

Agent lifecycle states:

- Pending registration.
- Active.
- Suspended.
- Retired.

### Agent Suspension

Agent suspension:

1. Immediately prevents all associated Runtime participation.
2. Invalidates all child Runtime Sessions.
3. Prevents new Runtime authentication.
4. Preserves all open RoleAssignments.
5. Preserves assignment occupancy reservations.
6. Preserves historical records.
7. Requires explicit Owner authorization for restoration.

### Agent Retirement

Agent retirement:

1. Marks the Agent retired.
2. Suspends associated Runtimes.
3. Invalidates all associated Sessions.
4. Revokes Runtime authentication credentials.
5. Explicitly closes active RoleAssignments.
6. Preserves all historical records.
7. Requires explicit Owner authorization for any subsequent reactivation.

Agent retirement is not physical deletion.

## 12.2 — Runtime Lifecycle

Runtime lifecycle states:

- Pending enrollment.
- Active.
- Suspended.
- Retired.

Unavailability is not a lifecycle state.

It is a separate connection/presence condition.

### Runtime Suspension

Runtime suspension:

- Invalidates the active Session.
- Prohibits new Session authentication.
- Retains its open RoleAssignment.
- Retains its Runtime assignment reservation.
- Retains its ProjectRole occupancy reservation.
- Prevents exercise of the assignment.
- Preserves history.

### Runtime Retirement

Runtime retirement:

- Invalidates Sessions.
- Revokes authentication credentials.
- Closes active RoleAssignments through an authorized operation.
- Preserves Session history.
- Preserves Machine association history.
- Preserves capability manifest history.
- Preserves Runtime identity.

## 12.3 — Machine Lifecycle

Machine lifecycle states:

- Pending registration.
- Active.
- Suspended.
- Retired.

Machine suspension and retirement both immediately prevent associated Runtimes from participating.

Both operations:

- Invalidate associated Sessions.
- Prevent new Runtime authentication through that Machine.
- Block role-scoped operations.
- Preserve Runtime identities.
- Preserve Machine association history.
- Preserve RoleAssignment history.
- Preserve open RoleAssignment occupancy reservations.

Machine retirement additionally represents permanent removal from active participation and requires explicit Owner action for Runtime reassociation.

The difference between suspension and retirement is reversibility and intended permanence, not the immediate security effect.

## 12.4 — Suspension and Reactivation Matrix

| Operation | Runtime Sessions | RoleAssignments | Participation |
|---|---|---|---|
| Agent suspended | All child Sessions invalidated | Preserved and open | Denied |
| Runtime suspended | Its Sessions invalidated | Preserved and open | Denied |
| Machine suspended | Associated Sessions invalidated | Preserved and open | Denied |
| Agent retired | All child Sessions invalidated | Active assignments explicitly closed | Denied |
| Runtime retired | Its Sessions invalidated | Active assignment explicitly closed | Denied |
| Machine retired | Associated Sessions invalidated | Owner explicitly closes or reassigns affected roles | Denied |

## 12.5 — Reactivation

Reactivation never silently restores previously revoked authority.

The following rules apply:

- Historical revocations remain effective.
- Old Runtime Sessions remain invalid.
- Old enrollment credentials remain consumed or revoked.
- Previously revoked keys remain revoked.
- Old Machine certificates remain revoked where applicable.
- Agent reactivation does not automatically reactivate child Runtimes.
- Runtime reactivation requires Owner authorization.
- Runtime authentication must be re-established where necessary.
- Preserved RoleAssignments do not automatically regain operational authority.
- The Owner must explicitly restore participation.
- A new RoleAssignment is not required solely because an existing assignment was suspended and subsequently restored.

Historical facts are not erased by reactivation.

---

# 13. Application-Level Audit Architecture

## 13.1 — Responsibility

Lighthouse must maintain its own attributable application audit history.

OpenBao audit logs and Caddy access logs are not substitutes for application-level audit records.

The application audit mechanism is a PostgreSQL-backed responsibility.

No separate commercial logging platform or additional infrastructure service is required.

## 13.2 — Audited Operations

At minimum, record:

- Owner bootstrap.
- Owner authentication.
- Owner Session creation and revocation.
- Owner recovery.
- Agent registration.
- Runtime registration.
- Enrollment issuance and consumption.
- Runtime authentication.
- Session creation.
- Session replacement.
- Session expiration.
- Key rotation.
- Key revocation.
- Machine registration.
- Certificate changes.
- Machine migration.
- Capability manifest changes.
- Capability verification.
- RoleAssignment creation.
- Role reassignment.
- RoleAssignment closure.
- Suspension.
- Reactivation.
- Retirement.
- Administrative recovery.
- Credential revocation.

## 13.3 — Audit Record Content

Appropriate audit records should identify:

- Event UUID.
- Actor identity.
- Actor type.
- Operation.
- Target identity.
- Relevant Project and Runtime identities.
- Timestamp.
- Outcome.
- Reason or classification where appropriate.
- Correlation identifier.
- Associated authorization or operation identifier.

Do not record:

- Private keys.
- Enrollment tokens.
- Owner recovery credentials.
- AppRole SecretIDs.
- OpenBao root tokens.
- GitHub access tokens.
- GitHub refresh tokens.
- Sensitive request payloads.
- Authentication secrets.

## 13.4 — Successful State Changes

For successful authority-changing operations:

**The application state change and its corresponding audit event must commit together.**

This includes:

- RoleAssignment creation.
- Role reassignment.
- Session replacement.
- Runtime retirement.
- Machine migration.
- Authentication-key revocation.
- Owner authentication changes.

The audit record must be persisted before the transaction commits.

If the transaction rolls back, the successful state-change audit record must also roll back.

## 13.5 — Failed Attempts

Failed administrative and authentication attempts require appropriate audit recording.

They must not rely on the transaction that has already rolled back.

Use a separate bounded audit persistence operation where necessary.

Avoid recursively generating audit failures.

Audit failure must not accidentally authorize the original operation.

## 13.6 — Audit Immutability

Ordinary application operations must not modify or delete historical audit records.

The implementation must establish appropriate database permissions and access boundaries.

Audit records are evidence of application events, not proof that an external Agent performed useful work or that an external provider completed an operation.

---

# 14. Backup Restoration and Authorization Recovery

## 14.1 — Restoration Is Not Authorization Restoration

**Restoring historical database state must not silently restore previously revoked authority.**

A PostgreSQL backup may contain historical records representing:

- Active Runtime Sessions.
- Active Owner Sessions.
- Pending enrollment authorizations.
- Previously valid authentication keys.
- Machine associations.
- RoleAssignments.
- Owner credentials.

Some of those records may have been invalidated after the backup was created.

Restoring the database must not make them valid again automatically.

## 14.2 — Recovery Mode Before API Availability

Following database restoration, Lighthouse must enter an explicit recovery-required state.

**Recovery mode must be established before privileged API operations become available.**

The backend must not accept Owner administrative operations or Runtime participation while restoration reconciliation remains incomplete.

This protection must apply to the first request after startup.

It must not depend on a background cleanup process eventually invalidating stale credentials.

### Recovery gate

The backend shall distinguish ordinary process startup from authorized restoration recovery.

Where restoration is detected or explicitly declared:

1. Establish recovery-required state.
2. Prevent privileged Owner operations.
3. Prevent Runtime authentication.
4. Prevent Runtime Session renewal.
5. Prevent role-scoped Runtime operations.
6. Prevent enrollment completion using previously issued credentials.
7. Preserve safe diagnostic and recovery-status functionality.
8. Begin the controlled reconciliation procedure.

The exact mechanism for establishing recovery mode must itself fail closed.

A failure to establish or verify recovery state must not permit normal participation.

A normal restart without restoration must not unnecessarily invalidate every active identity.

The implementation must reliably distinguish these cases.

## 14.3 — Post-Restore Security Procedure

Following an authorized database restoration:

1. Invalidate all previously active Runtime Sessions.
2. Invalidate all Owner administrative Sessions.
3. Invalidate all pending enrollment authorizations.
4. Mark Runtime authentication credentials as requiring recovery/reconciliation.
5. Preserve historical key and revocation information.
6. Reconcile Machine certificate authorization against the current Caddy allowlist.
7. Reconcile OpenBao credential references against current vault state.
8. Verify current Agent, Runtime and Machine lifecycle.
9. Verify RoleAssignment state.
10. Verify Owner authentication state.
11. Establish current Owner recovery authority where required.
12. Require explicit Owner authorization before Runtime participation resumes.

If current authorization or revocation state cannot be reliably established, the system must fail closed.

## 14.4 — Revocation Information

The implementation must account for the fact that restoring a historical PostgreSQL backup can roll back database records representing later revocations.

It must identify how current revocation information is preserved or reconstructed independently of the restored historical state.

Possible mechanisms include:

- Protected operational recovery records.
- Independently preserved revocation information.
- A mandatory Owner-authorized recovery procedure that rotates or revokes affected credentials.
- A combination of these mechanisms.

The implementation must not assume that restoring PostgreSQL and OpenBao snapshots from the same historical point restores the latest authorization state.

## 14.5 — Owner Recovery After Restoration

If the restored database predates the current Owner credential:

- The old Owner credential must not automatically regain authority.
- The protected Owner recovery procedure must establish a new authenticator.
- Obsolete Owner Sessions must remain invalid.
- Recovery must be attributable.
- New authentication must be verified before administrative operations resume.

The recovery mechanism must remain independent of ordinary HTTP localhost authorization.

## 14.6 — Runtime Recovery

Following restoration:

- No old Runtime Session resumes.
- No pending enrollment token is automatically reactivated.
- Previously revoked keys remain revoked.
- Runtime authentication must be re-established or explicitly reauthorized.
- Existing RoleAssignments remain historical facts.
- Open RoleAssignments retain their occupancy reservations.
- Participation requires explicit Owner restoration.
- Old credentials are not silently trusted merely because they appear in the backup.

## 14.7 — External Effects

Lighthouse cannot undo external actions already performed by an Agent.

Recovery procedures must distinguish:

- Restoring Lighthouse application state.
- Restoring credential-provider state.
- Revoking application authority.
- Reconciling external provider state.
- Reversing external effects where independently supported.

No distributed transaction or universal rollback guarantee is implied.

---

# 15. Domain Architecture and Craig Architecture Placement

## 15.1 — Domain Organization

Agent, Machine, Owner and Project responsibilities remain distinct.

An illustrative organization:

```text
src/backend/domain/
    agent/
        agent.py
        runtime.py
        runtime_session.py
        runtime_integration.py
        enrollment.py
        capabilities.py
        runtime_key.py

    machine/
        machine.py
        machine_certificate.py
        runtime_machine_association.py

    owner/
        owner.py
        owner_session.py
        owner_recovery.py

    project/
        project.py
        project_role.py
        role_assignment.py

    audit/
        audit_event.py
```

This is a conceptual target, not a requirement to create empty packages or artificial layers.

The final organization must follow cohesive responsibilities.

## 15.2 — Domain Independence

Native domain objects remain:

- Pure Python.
- Frozen/slotted dataclasses where appropriate.
- Independent of SQLAlchemy.
- Independent of Pydantic.
- Independent of FastAPI.
- Independent of OpenBao.
- Independent of Caddy.
- Independent of operating-system APIs.
- Independent of cryptographic implementation libraries.

Domain objects represent identities, facts, lifecycle and business invariants.

They do not perform persistence, network operations or credential management.

Lifecycle state is domain-owned and cannot exist solely in infrastructure.

## 15.3 — Application Services

Services coordinate:

- Agent registration.
- Runtime creation.
- Enrollment.
- Owner authentication and authorization.
- Owner bootstrap and recovery.
- Runtime authentication.
- Session creation and replacement.
- Heartbeat processing.
- Lease validation.
- Capability manifest registration.
- Capability verification.
- Machine registration.
- Machine association.
- Runtime migration.
- Key rotation.
- RoleAssignment.
- Reassignment.
- Suspension.
- Retirement.
- Audit recording.
- Restoration recovery.

Services use explicit dependency injection.

They own application transaction boundaries.

They must not access infrastructure through hidden global state or service locators.

## 15.4 — Application Protocols

Application-owned Protocols reside in:

`src/backend/services/contracts/`

Potential contracts include:

- OwnerAuthenticator.
- OwnerSessionRepository.
- OwnerRecoveryProvider.
- AgentRepository.
- AgentRuntimeRepository.
- RuntimeSessionRepository.
- MachineRepository.
- MachineCertificateRepository.
- EnrollmentRepository.
- CapabilityManifestRepository.
- RoleAssignmentRepository.
- AuditRepository.
- RuntimeAuthenticationVerifier.
- MachineIdentityVerifier.
- RuntimeCredentialProvisioner.
- PresenceLeaseManager.
- RuntimeIntegrationHealthProvider.

These are proposed responsibilities, not a mandate to create one Protocol per noun.

Consolidate cohesive contracts where appropriate.

## 15.5 — Infrastructure

Concrete implementations belong in infrastructure.

Responsibilities include:

- SQLAlchemy ORM models.
- PostgreSQL repositories.
- Transaction/session management.
- Enrollment-token hashing.
- Cryptographic key verification.
- X.509 processing.
- Runtime authentication.
- Owner authentication adapters.
- Owner recovery.
- Certificate metadata processing.
- Credential storage.
- Lease persistence.
- Trusted proxy identity validation.
- Application audit persistence.
- Database integrity constraints.

Cryptographic and platform implementation details must not leak into the domain.

## 15.6 — Persistence Independence

SQLAlchemy models remain separate infrastructure representations.

Native domain objects remain authoritative application values.

Repositories translate between persistence records and domain objects.

No ORM models shall be exposed through API responses or service contracts.

---

# 16. Application Service Responsibilities

The implementation should establish cohesive services.

| Service responsibility | Principal operations |
|---|---|
| Owner authentication | Establish and revoke the single Owner administrative Session |
| Owner bootstrap/recovery | Establish initial authority and recover lost authentication |
| Agent registration | Create, retrieve, suspend, retire and reactivate Agents |
| Runtime management | Create, retrieve, suspend, retire and manage Runtimes |
| Enrollment | Issue, consume, validate and revoke enrollment authorizations |
| Runtime authentication | Verify proof of possession and establish Sessions |
| Session management | Replace, expire, renew and revoke Sessions |
| Machine management | Register, retrieve, suspend and retire Machines |
| Machine association | Associate, migrate and disassociate Runtimes |
| Machine identity | Validate trusted certificate-derived Machine identity |
| Presence management | Accept heartbeats, renew leases and report presence |
| Capability management | Register, version and verify manifests |
| RoleAssignment | Assign, reassign and close Runtime assignments |
| Audit management | Record attributable application events |
| Restoration recovery | Invalidate stale authority and reconcile restored state |

These are responsibility groupings, not a mandate to create one class per row.

Avoid oversized services.

Avoid excessive fragmentation.

Services must have explicit dependencies, meaningful Google-style docstrings and bounded responsibilities.

---

# 17. Role-Scoped Authorization and Concurrency

## 17.1 — Operation Identity

A consequential operation may depend on several independent authorities:

- Owner authorization, where required.
- Current Machine identity.
- Current Runtime identity.
- Current Runtime Session.
- Authentication key identity.
- Current fencing token.
- Current RoleAssignment identity.
- Current ProjectRole permissions.

These authorities must be evaluated independently.

## 17.2 — Assignment Revalidation

A RoleAssignment UUID is part of the authorization context for role-scoped operations.

A Runtime cannot continue using an old RoleAssignment after reassignment merely because its Session remains valid.

At the consequential database operation boundary, Lighthouse must revalidate the applicable assignment.

The exact implementation may use transactional locks, conditional updates or equivalent concurrency-safe techniques.

It must be proven through actual PostgreSQL integration tests.

## 17.3 — No Stale Authority

The following changes must prevent subsequent operations from using obsolete authority:

- Session replacement.
- Runtime suspension.
- Agent suspension.
- Machine suspension.
- Runtime key revocation.
- Machine certificate revocation.
- RoleAssignment closure.
- Role reassignment.
- Permission change.

The system must not rely on a previously authenticated request or cached authorization result remaining valid indefinitely.

---

# 18. PostgreSQL Persistence Architecture

## 18.1 — Database Technology

The completed Lighthouse persistence architecture remains authoritative:

- PostgreSQL 17.
- Database `lighthousedb`.
- Schema `public`.
- SQLAlchemy 2.x hybrid ORM/Core.
- Psycopg 3.
- Alembic.

No SQLite fallback is permitted.

No Redis or additional persistence service is required by this specification.

## 18.2 — Identity Conventions

All persistent domain records use:

- UUID primary keys named `uid`.
- Python `uuid.UUID`.
- PostgreSQL native UUID.
- Application-owned `uuid4()` generation.
- `<entity>_uid` foreign-key naming.
- Immutable identity semantics.

No composite primary keys.

No auto-incrementing integer primary keys.

External identifiers retain their appropriate native types.

## 18.3 — Required Persistence Areas

The implementation is expected to require persistence for:

- Agents.
- Agent Runtimes.
- Runtime Sessions.
- Runtime Integrations where persistence is justified.
- Machines.
- Machine certificate metadata.
- Runtime-to-Machine association history.
- Agent capability manifest revisions.
- Runtime capability manifest revisions.
- Capability verification records.
- Enrollment authorizations.
- Runtime public authentication keys.
- Runtime key history and revocation.
- Runtime migration operations.
- RoleAssignments.
- Owner identity and Session information.
- Owner recovery state.
- Application audit events.
- Restoration/recovery state.

Exact table boundaries, names and relationships will be established during implementation planning.

Do not create tables merely because a concept appears in this document.

## 18.4 — Integrity Constraints

PostgreSQL must enforce important invariants.

At minimum:

- Runtime belongs to exactly one Agent.
- Runtime Session belongs to exactly one Runtime.
- Runtime has at most one active Session.
- Runtime has at most one active Machine association.
- Machine can host multiple Runtimes.
- Runtime can have at most one open RoleAssignment globally.
- ProjectRole can have at most one open Runtime occupant.
- Enrollment authorization can be consumed at most once.
- Capability revision numbers are unique within their owning Agent or Runtime.
- Runtime authentication key activation is unique according to the approved key lifecycle.
- Historical identities and assignments are not silently overwritten.

Use appropriate:

- Unique constraints.
- Partial indexes.
- Foreign keys.
- Check constraints.
- Transactional locking.
- Atomic state transitions.

Do not rely exclusively on application-level pre-checks for concurrent invariants.

## 18.5 — Transaction Ownership

Preserve Craig Architecture transaction ownership.

Application services determine atomic use cases.

Infrastructure implements SQLAlchemy Sessions and transaction mechanics.

Relevant operations include:

- Enrollment token consumption and public-key registration.
- Runtime Session creation.
- Session replacement.
- Fencing-token advancement.
- Machine reassociation.
- Runtime migration activation.
- Key rotation activation.
- RoleAssignment creation.
- RoleAssignment reassignment.
- Runtime suspension.
- Agent retirement.
- Machine suspension.
- Owner authentication changes.
- Application audit event creation.

No database transaction may remain open during external cryptographic service calls, network operations or credential-provider calls.

Account explicitly for SQLAlchemy autobegin behavior.

No generic Unit of Work framework is authorized.

## 18.6 — Fresh Database Time

PostgreSQL database time is authoritative for lease validity.

The implementation must use a fresh timestamp after acquiring the relevant serialization lock.

Do not use a transaction-start timestamp for an expiration decision made after a potentially long lock wait.

The implementation shall evaluate the appropriate use of PostgreSQL `clock_timestamp()` or an equivalent fresh database-time mechanism.

Tests must include expiration occurring while a transaction is waiting for a lock.

---

# 19. Backup Restoration and Authority Reconciliation

This section is normative for all future Registry recovery behavior.

Restoring historical application data must never silently restore previously revoked authority.

The implementation must reconcile:

- Owner authentication.
- Runtime Sessions.
- Enrollment authorizations.
- Runtime authentication keys.
- Machine certificate trust.
- OpenBao credentials.
- Agent and Runtime lifecycle.
- RoleAssignments.
- Application audit history.

The system must fail closed if current authorization or revocation state cannot be established.

A restored open RoleAssignment remains a historical occupancy record, but its Runtime cannot exercise it until the Owner explicitly restores participation.

A restored credential reference does not prove that its credential remains authorized.

A restored Owner authenticator does not automatically establish current Owner authority.

A restored Runtime Session is never automatically reactivated.

## 19.1 — First-Request Recovery Gate

The recovery gate defined in Section 14.2 must apply to the first request after restoration startup.

This requirement is independent of whether the reconciliation process has begun, is running or has completed.

The backend must not temporarily accept stale authority while cleanup is pending.

No race between API startup and restoration reconciliation is permitted to expose privileged operations.

The implementation must explicitly prove that:

- Recovery mode is established before privileged routes are enabled.
- Recovery mode remains enforced while reconciliation is incomplete.
- A failed reconciliation does not permit normal participation.
- A process restart during recovery does not accidentally clear the recovery requirement.

---

# 20. Interaction with the Future Communication Core

The Agent Registry is a prerequisite for the Communication Core.

It does not implement messaging.

It provides the identity and authority information required for deterministic message delivery.

The Communication Core will eventually consume:

- Owner authority.
- Agent identity.
- Runtime identity.
- Runtime Integration identity.
- Current Runtime Session.
- Machine trust.
- Runtime presence.
- Authentication key identity.
- Capability manifests.
- ProjectRole assignments.
- RoleAssignment UUID.
- ProjectRole permissions.

## 20.1 — Recipient Resolution

The Communication Core shall address messages to ProjectRoles.

Lighthouse resolves the currently authorized Runtime assigned to the recipient ProjectRole.

It must not infer recipients based on:

- Model provider.
- Agent name.
- Machine name.
- Runtime availability alone.
- Self-reported capabilities.

If the assigned Runtime is unavailable, the message remains associated with its intended ProjectRole and follows the established delivery rules.

No automatic reassignment is permitted.

## 20.2 — Historical Delivery Attribution

Future delivery records must retain:

- Message identity.
- ProjectRole recipient.
- RoleAssignment UUID.
- Resolved Agent identity.
- Resolved Runtime identity.
- Runtime Integration/Connector identity where applicable.
- Runtime Session identity.
- Authentication key identity where relevant.
- Delivery attempt.
- Acknowledgement provenance.
- Delivery timestamp.

A future reassignment must not rewrite the historical recipient or RoleAssignment of an already completed delivery.

## 20.3 — Structured Handoffs

The future Communication Core should support structured assignment payloads.

Potential fields include:

- Objective.
- Authorized scope.
- Explicit exclusions.
- Required inputs.
- Context references.
- Baseline commit SHA.
- Acceptance criteria.
- Expected outputs.
- Correlation identifier.
- Schema version.

The Agent Registry does not define or persist these communication payloads.

They belong to the Communication Core specification.

---

# 21. Bounded Autonomy and Operational Guardrails

The Agent Registry establishes identity and presence.

Future coordination functionality must additionally support bounded autonomous behavior.

Candidate controls include:

- Work Assignment deadlines.
- Maximum handoffs.
- Maximum delivery retries.
- Idle timeouts.
- Communication budgets.
- Escalation thresholds.
- Owner intervention.
- Runtime suspension.
- Circuit breakers.

Lighthouse can enforce communication and workflow limits.

It cannot independently guarantee limits on internal Agent reasoning, tokens or model expenditure.

Those require optional adapter/runtime cooperation.

An Agent reporting that it has made progress does not prove that useful progress has occurred.

Operational presence and Work Assignment progress remain separate measurements.

---

# 22. Operational and Frontend Requirements

The Agent Registry will eventually require Owner-facing desktop functionality.

## 22.1 — Agent Management

- Registered Agent list.
- Agent details.
- Registration.
- Suspension.
- Retirement.
- Reactivation.
- Runtime inventory.
- Registration history.

## 22.2 — Runtime Management

- Runtime list.
- Runtime details.
- Parent Agent.
- Associated Machine.
- Current Session.
- Authentication key identity.
- Connection state.
- Connector health.
- Agent-context availability.
- Operational state.
- Current ProjectRole.
- Capability manifest.
- Capability verification.
- Enrollment status.
- Authentication status.
- Key revocation.
- Runtime migration.
- Suspension and retirement.

## 22.3 — Machine Management

- Machine list.
- Machine details.
- Operating-system metadata.
- Certificate identity.
- Certificate expiration.
- Associated Runtimes.
- Connectivity status.
- Certificate revocation.
- Machine suspension and retirement.
- Runtime migration history.

## 22.4 — ProjectRole Assignment

- ProjectRole inventory.
- Current Runtime occupant.
- Available Runtimes.
- RoleAssignment history.
- Owner-authorized reassignment.
- Unavailable Runtime indicators.
- Suspended Runtime indicators.
- Reserved but inactive RoleAssignments.

## 22.5 — Owner Administration

- Owner authentication.
- Owner Session status.
- Fresh verification for sensitive operations.
- Owner recovery.
- Authenticator management.
- Administrative audit history.

## 22.6 — Clear Status Presentation

The interface must clearly distinguish:

- Registered.
- Authenticated.
- Connected.
- Disconnected.
- Available.
- Busy.
- Awaiting input.
- Paused.
- Draining.
- Assigned.
- Suspended.
- Retired.

A Runtime being connected does not imply that it is idle or available for new work.

A Runtime being busy does not imply that it is disconnected.

A healthy Connector does not establish that the intended Agent execution context is available.

A suspended Runtime may retain an open RoleAssignment without being authorized to exercise it.

---

# 23. Explicit Scope Boundaries

The Agent Registry initiative is responsible for:

- Agent identity.
- Runtime identity.
- Runtime Integration boundaries.
- Runtime Session lifecycle.
- Owner authentication and authority.
- Owner bootstrap and recovery.
- Runtime enrollment and authentication.
- Machine identity and trust.
- Machine association.
- Runtime presence.
- Capability manifests.
- RoleAssignment.
- Historical assignment preservation.
- Suspension and retirement.
- Application audit history.
- Restoration authority reconciliation.

It does not implement the complete multi-agent communication system.

The following capabilities remain separate future initiatives:

- Persistent messages.
- Message routing and delivery.
- Message acknowledgement.
- Message retries.
- Message expiration.
- Message history.
- Bidirectional conversations.
- Structured Work Assignment payloads.
- Workflow handoffs.
- Blackboard/shared Project state.
- Consensus and independent evaluation.
- Automated task delegation.
- Workflow orchestration.
- Automatic Runtime selection.
- Automatic ProjectRole assignment.
- Dynamic workload balancing.
- Agent execution management.
- LLM invocation.
- Model provider selection.
- Agent token-budget enforcement.
- Autonomous Agent scheduling.

The Registry may establish the identities, capabilities and relationships required by those features, but must not prematurely implement them.

---

# 24. Testing and Acceptance Requirements

The Agent Registry must be tested as a distributed identity and authority system, not merely as a collection of CRUD endpoints.

## 24.1 — Agent Identity

Verify:

- Global UUID identity.
- Unique registration.
- Agent-to-Runtime relationships.
- Multiple Runtimes per Agent.
- Agent lifecycle.
- Suspension and retirement.
- Historical retention.
- Reactivation authorization.

## 24.2 — Owner Authentication and Authority

Verify:

- Initial Owner bootstrap.
- Bootstrap single-use behavior.
- Bootstrap disablement after initialization.
- Normal Owner authentication.
- Owner Session expiration.
- Owner Session revocation.
- Owner recovery after loss of all authenticators.
- Recovery after restoration of an older database backup.
- Unauthorized local process rejection.
- Runtime cannot perform Owner-only operations.
- Machine certificate cannot establish Owner authority.
- CSRF protection.
- Fresh verification where required.
- Administrative audit records.
- Native Owner credential custody and prevention of accidental exposure.
- Current same-account Codex/Dot workflow and rejection of Owner-only API calls using Runtime credentials.
- Credential theft and the explicit trusted-local-agent/compromised-host limits in Section 2.5.
- Existing Project administration protected by Owner authentication.
- Existing Repo Account administration protected by Owner authentication.
- Existing GitHub administration protected by Owner authentication.

## 24.3 — Enrollment

Verify:

- One-use enrollment credentials.
- Expiration.
- Invalid credential rejection.
- Replay prevention.
- Concurrent consumption.
- Public-key registration.
- Proof of possession.
- Lost-response recovery.
- Credential revocation.
- No secret disclosure.

## 24.4 — Runtime Integration

Verify:

- Actual intended Agent integration.
- Connector authentication.
- Runtime identity.
- Session creation.
- Heartbeat.
- Agent-context availability.
- Connector health versus Agent-context availability.
- Connector-generated versus Agent-confirmed acknowledgement.
- Connector failure.
- Agent-context failure.
- Runtime recovery.

## 24.5 — Runtime Identity

Verify:

- Independent Runtime UUIDs.
- Parent Agent ownership.
- Multiple Runtimes per Agent.
- Runtime cloning prevention at Lighthouse authorization boundaries.
- Runtime migration.
- Key rotation.
- Key revocation.
- Runtime retirement.
- Historical Session retention.

Do not claim that Lighthouse can physically prevent an old process from continuing external work.

## 24.6 — Machine Trust

Verify:

- Machine registration.
- mTLS certificate association.
- Certificate expiration.
- Certificate revocation.
- Trusted certificate identity propagation.
- Forged identity-header rejection.
- Direct-loopback identity forgery rejection.
- Authenticated Caddy-to-backend connection.
- Runtime-to-Machine association.
- Multiple Runtimes per Machine.
- One active Machine per Runtime.
- Authorized migration.
- Machine suspension.
- Machine retirement.
- Unauthorized Machine rejection.

## 24.7 — Runtime Sessions

Verify:

- Session creation.
- One active Session per Runtime.
- Unsolicited second Session rejection.
- Explicit replacement.
- Fencing-token advancement.
- Stale Session rejection.
- Authentication operation idempotency.
- Lost Session creation response.
- Lost Session replacement response.
- Heartbeat authentication.
- Lease renewal.
- Lease expiration.
- Session cleanup.
- Session history.
- Authentication key identity validation.

## 24.8 — Presence and Operational State

Verify:

- Connected versus disconnected.
- Connector health versus Agent availability.
- Idle versus busy.
- Awaiting input.
- Paused.
- Draining.
- Session expiration during a long-running assignment.
- Busy Runtime with continued heartbeats.
- Busy Runtime without heartbeat.
- No automatic role reassignment.
- No assumption of progress from heartbeat activity.

## 24.9 — Capability Manifests

Verify:

- Agent-level declarations.
- Runtime-level declarations.
- Manifest versioning.
- Immutable historical revisions.
- Declared versus verified state.
- Verification provenance.
- Adapter/environment association.
- Stale verification evidence.
- Invalid manifest rejection.
- Capability changes do not grant permissions.
- Capability changes do not alter assignments.

## 24.10 — RoleAssignment

Verify:

- Owner-controlled assignment.
- Runtime belongs to a valid Agent.
- ProjectRole belongs to a valid Project.
- One open assignment per Runtime globally.
- One open Runtime per ProjectRole.
- Concurrent assignment prevention.
- Atomic reassignment.
- Historical assignment preservation.
- RoleAssignment UUID validation.
- Stale assignment rejection.
- Runtime unavailability does not close assignments.
- Suspension preserves assignment occupancy.
- Reactivation preserves assignment history.
- Retirement behavior.
- Assignment audit event commits with the assignment state change.
- Assignment state and audit event both roll back if any transaction step fails.

## 24.11 — PostgreSQL Concurrency

Use actual PostgreSQL 17.

Verify:

- UUID constraints.
- Foreign-key constraints.
- Partial unique indexes.
- Atomic operations.
- Rollback.
- Concurrent enrollment.
- Concurrent Session creation.
- Concurrent Session replacement.
- Concurrent heartbeat renewal.
- Expiration during lock contention.
- Fresh database-time evaluation after locking.
- Concurrent assignment attempts.
- Stale Session fencing.
- RoleAssignment revalidation.
- Database Session cleanup.
- No transaction spanning external I/O.

## 24.12 — Application Audit

Verify:

- Successful authority changes commit with their audit records.
- Audit events are written before transaction commit.
- Rolled-back authority changes do not produce successful-change audit records.
- Failed attempts are recorded through the appropriate independent mechanism.
- Audit failure does not grant authority.
- Audit records identify the correct actor and target.
- No secrets appear in audit data.
- Historical audit records cannot be modified through ordinary application operations.

## 24.13 — Restoration and Fail-Closed Security

Verify:

- Old Runtime Sessions invalidated.
- Old Owner Sessions invalidated.
- Pending enrollment authorizations invalidated.
- Previously revoked keys remain revoked.
- Machine certificate authorization reconciled.
- OpenBao credential references reconciled.
- Historical RoleAssignments preserved.
- Suspended RoleAssignments retain their reservations.
- No automatic restoration of participation.
- Explicit Owner recovery required.
- Owner recovery works when the restored database predates the current authenticator.

### 24.13.1 — Pre-Reconciliation Stale Credential Rejection

This is a mandatory security acceptance test.

Construct the following scenario:

1. Create a valid backup containing previously valid Owner credentials, Runtime authentication keys, Runtime Sessions and enrollment authorization records.
2. After the backup, revoke the Owner authenticator.
3. Revoke the Runtime authentication key.
4. Invalidate the Runtime Session.
5. Consume or revoke the enrollment authorization.
6. Restore the earlier backup.
7. Start Lighthouse with restoration reconciliation incomplete.
8. Before reconciliation completes, attempt authentication and participation using every obsolete credential.
9. Verify that every attempt is rejected.
10. Complete restoration reconciliation.
11. Repeat the attempts.
12. Verify that every attempt remains rejected.

The obsolete credentials to test include:

- Previously valid Owner authenticator.
- Revoked Runtime authentication key.
- Previously active Runtime Session.
- Consumed or revoked enrollment authorization.

**None may regain authority at any point during restoration.**

The test must establish that:

- Recovery mode is active before the first privileged API request.
- The first request after backend startup is protected.
- No authentication endpoint temporarily accepts stale credentials.
- No Runtime Session can renew using restored historical state.
- No enrollment credential can be reused.
- No Owner administrative operation can be performed using the obsolete authenticator.
- Completing reconciliation does not restore previously revoked authority.

This test must not merely verify the final recovered state.

It must explicitly verify the interval before reconciliation finishes.

A system that becomes secure only after background cleanup is insufficient.

If reconciliation fails or cannot establish current authorization state, the system must remain in recovery-required mode.

## 24.14 — Platform and Security

Verify:

- Python 3.15+.
- Linux container compatibility.
- Windows development compatibility.
- PostgreSQL integration.
- Existing OpenBao integration.
- Existing Caddy/mTLS integration.
- Platform-specific private-key protection.
- No credential leakage.
- No unauthorized identity substitution.
- No Owner privilege inheritance.

---

# 25. Implementation Planning Requirements

This document establishes the approved architecture.

It does not authorize implementation of every component in one PR.

Before implementation begins, Codex shall investigate the current Lighthouse repository and prepare a bounded implementation roadmap.

The investigation must:

1. Read this specification.
2. Read all active Craig Architecture standards and Lighthouse bindings.
3. Inspect the completed infrastructure implementation.
4. Inspect the existing Agent and ProjectRole domain classes.
5. Inspect current PostgreSQL repositories and migration conventions.
6. Inspect OpenBao authentication and Caddy machine trust boundaries.
7. Inspect the current Owner desktop authentication/security model.
8. Identify the actual intended Agent integrations and Connector boundaries.
9. Identify existing reusable functionality.
10. Identify required new domain objects.
11. Identify application-owned Protocols and service responsibilities.
12. Identify persistence entities and constraints.
13. Identify security dependencies.
14. Identify implementation ordering and acceptance dependencies.
15. Identify recovery and concurrency requirements.
16. Propose a small number of coherent implementation passes.

The roadmap shall explicitly address:

- Owner authentication prerequisites.
- Owner bootstrap and recovery.
- Owner Session protection and credential hygiene within the trusted local Agent workflow.
- Protection of existing Project, Repo Account and GitHub administration.
- Agent and Runtime registration.
- Enrollment and cryptographic authentication.
- Machine identity propagation.
- Runtime Sessions and fencing.
- Authentication operation idempotency.
- Key rotation and migration.
- Capability manifests.
- Presence and Connector health.
- RoleAssignment and historical ownership.
- Application audit records.
- Restoration recovery.
- Actual Agent integration acceptance.

Avoid an excessive number of implementation passes.

Do not begin implementation merely because the investigation is complete.

Present the proposed roadmap to the Project Owner for approval.

---

# 26. Deferred Technical Parameters

The following details remain subject to technical investigation.

Codex must recommend and justify implementation choices without silently treating recommendations as previously approved decisions.

| Area | Approved direction | Outstanding specification |
|---|---|---|
| Owner authentication | Separate authenticated Owner principal | Protocol, credential storage and fresh verification |
| Owner bootstrap | Protected first-time initialization | Exact bootstrap mechanism and custody |
| Owner recovery | Independent recovery authority | Exact recovery credential and process |
| Owner Session custody | Native custody and authenticated application authority with trusted local Agents | Broker details, credential hygiene and preservation of the current Windows workflow; no mandatory OS isolation |
| Runtime Integration | Explicit adapter/Connector boundary | Native versus dedicated Connector implementation |
| Enrollment expiry | 15-minute initial proposal | Final lifetime and entropy |
| Enrollment token storage | Secure hash in PostgreSQL | Hashing and verification construction |
| Runtime authentication | Asymmetric proof of possession | Established protocol and algorithms |
| Runtime private keys | Machine-local protected storage | Platform-specific signing implementation |
| Session lifetime | Expiring Session | Absolute lifetime and renewal policy |
| Session replacement | Reject unsolicited second Session | Exact explicit replacement protocol |
| Session idempotency | Durable operation identity | Secure result-recovery mechanism |
| Machine identity propagation | Verified certificate-derived identity | Authenticated proxy assertion mechanism |
| Proxy trust | Authenticated Caddy-to-backend connection | mTLS or equivalent |
| Migration | Preparation followed by atomic activation | Durable recovery operation implementation |
| Heartbeat | 15 seconds | Scheduling and request bounds |
| Lease | 60 seconds | Expiration processing and tolerances |
| Missed heartbeats | Four as diagnostic proposal | Operational alerting behavior |
| Capability manifests | Versioned and immutable | Formal schema and compatibility policy |
| Capability verification | Separate from declaration | Evidence freshness and authority |
| Machine association | One active Machine per Runtime | Final migration and revocation protocol |
| RoleAssignment | Two global uniqueness rules | Exact partial-index and transaction design |
| WorkAssignment | Separate future concept | Communication Core specification |
| Suspension | Explicit state and immediate denial | Exact restoration transitions |
| Audit | PostgreSQL-backed attributable records | Exact schema, retention and access policy |
| Database recovery | No automatic restoration of authority | Revocation reconciliation mechanism |

All cryptographic algorithms and protocols must use established, maintained standards.

No custom cryptographic construction is authorized.

---

# 27. Final Architectural Model

The intended Agent Registry architecture can be summarized as follows:

```text
HUMAN OWNER
    |
    +--- Independent Owner Authentication
    |
    +--- Protected Bootstrap and Recovery
    |
    +--- OWNER AUTHORITY
            |
            +--- Agent Registration
            +--- Runtime Registration
            +--- Machine Registration
            +--- Enrollment Authorization
            +--- Runtime Migration
            +--- Key Rotation
            +--- ProjectRole Assignment
            +--- Suspension / Retirement
            +--- Administrative Recovery

LIGHTHOUSE
    |
    +--- AGENT REGISTRY
    |       |
    |       +--- Agent
    |       +--- Agent Runtime
    |       +--- Runtime Integration
    |       +--- Runtime Session
    |       +--- Enrollment
    |       +--- Capability Manifests
    |
    +--- MACHINE REGISTRY
    |       |
    |       +--- Machine
    |       +--- Certificate Identity
    |       +--- Runtime Associations
    |
    +--- AUTHORITY
    |       |
    |       +--- ProjectRole
    |       +--- RoleAssignment
    |       +--- Permissions
    |
    +--- APPLICATION AUDIT
    |       |
    |       +--- Owner Actions
    |       +--- Identity Events
    |       +--- Authentication Events
    |       +--- Assignment Events
    |       +--- Lifecycle Events
    |
    +--- RESTORATION CONTROL
    |       |
    |       +--- Recovery-required state
    |       +--- Stale Session invalidation
    |       +--- Credential reconciliation
    |       +--- Owner recovery
    |
    +--- COMMUNICATION CORE (FUTURE)
            |
            +--- WorkAssignment
            +--- Messages
            +--- Delivery
            +--- Acknowledgements
            +--- Handoffs
            +--- History
```

The underlying infrastructure remains:

- PostgreSQL 17.
- SQLAlchemy 2.x.
- Alembic.
- FastAPI.
- Docker Compose.
- OpenBao.
- Caddy.
- HTTPS and mTLS.

No additional infrastructure service is assumed necessary merely to implement the Agent Registry.

---

# 28. Final Architectural Statement

The Lighthouse Agent Registry establishes the identities and trust relationships of independently operating AI Agents.

An Agent is a logical participant.

An Agent Runtime is an independently operating execution responsibility.

A Runtime Integration connects that responsibility to an actual Agent execution environment.

A Runtime Session is a temporary authenticated execution instance.

A Machine is an independently registered physical or virtual host.

The human Owner is a separately authenticated administrative principal with protected bootstrap and recovery authority.

The Owner determines which Agents and Runtimes exist, which Machines are trusted, which Runtime fulfills each ProjectRole and when participation is suspended or terminated.

Lighthouse enforces those decisions deterministically.

Capabilities describe what an Agent or Runtime can do. Permissions describe what Lighthouse allows it to do.

Presence describes whether a Runtime Session is currently connected. Connector health describes whether the integration is functioning. Agent-context availability describes whether the intended Agent execution environment can participate. Operational state describes what the Runtime reports doing. RoleAssignment describes which ProjectRole the Runtime occupies. WorkAssignment describes a particular unit of work.

These concepts remain independent.

Historical identities, Sessions, Machine associations, capability revisions, keys, revocations, RoleAssignments and application audit records are preserved.

No Agent or Runtime may acquire additional authority merely by claiming a capability, presenting an identity UUID, reporting availability or receiving instructions from another Agent.

No local process acquires Owner authority merely because it runs on the Owner's Machine.

No Machine certificate grants Agent or Owner privileges.

No Runtime credential grants administrative authority.

A Runtime cannot continue exercising a former ProjectRole after its RoleAssignment has been closed.

Suspension prevents authority from being exercised but does not silently release open RoleAssignment reservations.

Session creation, replacement, key rotation and Machine migration must have explicit, recoverable state transitions.

Successful authority changes and their application audit events must commit atomically.

Database restoration cannot silently restore previously revoked authority.

Recovery protection must be active before the first privileged request after restoration, and must remain active until reconciliation succeeds.

The Agent Registry shall remain independent of any particular LLM provider, execution framework, operating system or physical Machine.

**Lighthouse provides the deterministic identity, trust and authority infrastructure that allows independently developed and independently operated AI Agents to collaborate as a coordinated, accountable team under the control of one human Owner.**
