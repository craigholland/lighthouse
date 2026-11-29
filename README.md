# Lighthouse

Lighthouse is a new, in-development platform for bidirectional communication
and coordination between independently registered AI development agents.

The new implementation has not yet begun. New architecture and implementation
requirements must be explicitly defined and approved before development starts.

## Repository organization

The [Craig Architecture standards](docs/architecture/standards/README.md) govern
new work. Read [AGENTS.md](AGENTS.md) and the nearest applicable `__ai__.md`.
The repository currently contains only guidance and provisional directory
boundaries; these paths do not approve functionality or a technology choice.

| Path | Intended responsibility |
| --- | --- |
| [src/frontend/](src/frontend/) | User interface and presentation; [local contract](src/frontend/__ai__.md). |
| [src/backend/](src/backend/) | Domain rules, application services, and outer infrastructure; [local contract](src/backend/__ai__.md). |
| [docs/architecture/standards/](docs/architecture/standards/) | Authoritative Craig Architecture guidance. |
| [docs/development/](docs/development/) | Development guidance and approved decisions; [local contract](docs/development/__ai__.md). |
| [config/](config/) | Future application configuration; format not yet defined. |
| [tests/](tests/) | Future new-implementation tests; no test suite is defined. |

The backend reserves `domain/`, `services/api/`, and infrastructure locations for
database, Codex, GitHub, and SQLite responsibilities. Their contracts and
implementation are not yet defined. The database/SQLite division and exact API
interface await separately approved requirements.

## Historical archive

The [_archive/](_archive/) directory preserves the legacy implementation and
its original relative file structure. Archived code and documentation are
historical references, **not the authoritative architecture, requirements, or
instructions for the new implementation**.
