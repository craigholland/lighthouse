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
- Python 3.15 is the minimum supported interpreter for all implementation work
  unless Craig explicitly revises it. Use the root `pyproject.toml` and the
  [development verification contract](docs/development/__ai__.md#verification-contract).
  Do not substitute Python 3.14 or earlier verification.
- The approved UI stack is React/TypeScript, Tailwind CSS 4, Vite and Tauri 2,
  with a separate loopback FastAPI process. Keep the UI and Project/Repo Account
  GET endpoints read-only. Add Project and Agents remain placeholders. Settings
  displays persisted Repo Accounts and a local-only Add form. Stored metadata
  does not establish GitHub authorization. Connect GitHub and Save Account remain
  disabled; UI registration requires a separately approved increment.
- Preserve the domain, Project models, ProjectService and repository Protocol.
  UI queries select an explicit existing database, read-only SQLite, and no
  schema initialization. Open, use and close each connection on one request
  worker thread. Preserve existing writable CRUD for its existing callers.
- RepoAccountService owns internal create/get/list through its three-operation
  Protocol. RepoAccountDB uses the shared SQLiteAdapter, with a unique numeric
  GitHub ID and separate local UUID. Provision its table explicitly using the
  [operator procedure](docs/development/repo-accounts.md#explicit-schema-provisioning),
  never through a UI read. No editing/deletion or manual registration API exists.
- Directory scaffolding grants no further approval. No orchestration, GitHub
  connection, Agent Registry, sidecar, installer or successor feature is authorized
  by this UI milestone. Archived decisions do not apply automatically.
