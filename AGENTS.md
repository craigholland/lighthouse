# Lighthouse agent instructions

- `_archive/` contains historical material only. Its specifications,
  implementation patterns, task instructions, and acceptance criteria are not
  authoritative for the new Lighthouse.
- Do not import, execute, reuse, or modify archived code unless specifically
  authorized.
- Do not assume legacy APIs, database schemas, agent integrations, GitHub
  workflows, or architectural decisions remain applicable.
- New implementation work requires newly approved requirements.
- Craig remains Project Owner and retains merge authority. Codex remains Lead
  Engineer and Dot remains Implementation Engineer until formally revised.
- Read the [Craig Architecture standards](docs/architecture/standards/README.md)
  and the nearest applicable `__ai__.md` before future work. The
  [backend](src/backend/__ai__.md), [frontend](src/frontend/__ai__.md), and
  [development documentation](docs/development/__ai__.md) contracts describe
  the current provisional boundaries and their unresolved decisions.
- Follow the [Lighthouse architectural bindings](docs/architecture/lighthouse-bindings.md):
  reusable native application types belong in `src/backend/domain/`, application
  exceptions in `domain/errors/`, and application Protocols in `services/contracts/`.
  Pydantic service models remain in `services/models/`; infrastructure-specific
  representations and exclusively private execution state retain their semantic
  owners. Use absolute Python imports in production/tests under `src.backend`
  and meaningful Google-style docstrings throughout Python production code.
  Structural remediation preserves fields, signatures, assertions and behavior.
  `RegistrationResult` remains a
  service-output representation in `services/models/` because it wraps a Pydantic
  account model; do not move that dependency into the domain or redesign it.
  Production modules, classes and explicit callables have Google-style docstrings.
  Preserve their documented limitations: partial test-double conformance, soft
  provider I/O bounds, process-local state, separate vault/SQLite recovery, strict
  read availability and Windows/live-proof limits. The final assessment reports
  these without changing behavior. Further fixes or functional development require
  separate Owner direction; documentation coverage is not a production-readiness claim.
- Python 3.15 is the minimum supported interpreter for all implementation work
  unless Craig explicitly revises it. Use the root `pyproject.toml` and the
  [development verification contract](docs/development/__ai__.md#verification-contract).
  Do not substitute Python 3.14 or earlier verification.
- The approved UI stack is React/TypeScript, Tailwind CSS 4, Vite and Tauri 2,
  with a separate loopback FastAPI process. Preserve read-only Project/Repo Account
  GET routes. Add Project uses protected discovery and verified local registration;
  Agents remains a placeholder. Settings supports GitHub
  App device authorization and explicit one-owner registration, with Connect
  unavailable until operator setup. Stored metadata alone never establishes access.
- Projects have permanent local UUID, owner UUID and numeric repository identity.
  ProjectUpdate changes only user-owned name/description; repository full name is
  GitHub-owned metadata. Follow the [Project contract](docs/development/projects.md).
  UI queries select an explicit existing database, read-only SQLite, and no
  schema initialization. Open, use and close each connection on one request
  worker thread. SQLite foreign keys are enabled before normal transactions.
  ProjectDB enforces unique numeric repositories and existing owner relationships.
  Table replacement is a separate backup-first operator action, never automatic.
- RepoAccountService owns internal create/get/list through its three-operation
  Protocol. RepoAccountDB uses the shared SQLiteAdapter, with a unique numeric
  GitHub ID and separate local UUID. Provision its table explicitly using the
  [operator procedure](docs/development/repo-accounts.md#explicit-schema-provisioning),
  never through a UI read. Registration resolves an opaque candidate against
  verified backend state; no manual identity bypass or account editing/deletion.
- Follow the [GitHub authorization guide](docs/development/github-authorization.md).
  Tokens stay in backend state/Windows Credential Manager, never SQLite/frontend/
  logs or tracked configuration. No App private key/client secret/installation
  token is used. Keep the integration App separate from Codex and Dot identities.
  Provision the non-secret binding table explicitly; registration uses existing-only
  writable SQLite with same-thread ownership and no schema initialization.
- Preserve exact Origin/session-CSRF validation, bounded JSON requests, no-store
  authorization responses, finite attempts, cancellation and safe refresh claims.
  No live credentials/installations/App settings may be changed without explicit
  Owner authorization. Synthetic fixtures are not live authorization evidence.
- Follow the mandatory Record Identity Standard: each persistent record has an
  independent immutable uid UUID, with <entity>_uid foreign keys. Preserve external
  and transient identifiers; no identity aliases. The [consolidated upgrade](docs/development/database-upgrade.md)
  preserves owner UUIDs, protected references and binding identities; it never runs
  automatically. Live upgrade/check/discovery require explicit Owner authority;
  preserve the existing database path, account identities and protected references.
  Live Project acceptance requires the Owner's repository selection and approval of
  each Save. Follow the [Add Project workflow](docs/development/add-project.md).
- Directory scaffolding grants no further approval. GitHub repository mutation,
  Issues/PR integration, agents, messaging, orchestration, sidecars, installers and
  successor work remain unapproved. Archived decisions do not apply automatically.
