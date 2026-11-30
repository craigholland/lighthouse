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
- Implementation is currently limited to the approved domain data types,
  permission definitions, Project models, CRUD service, repository Protocol,
  and Project-only SQLite persistence through ProjectDB and the shared
  SQLiteAdapter. Directory scaffolding grants no further approval of functionality,
  contracts, frameworks, or integrations. Archived
  Lighthouse-specific architectural decisions do not apply automatically.
