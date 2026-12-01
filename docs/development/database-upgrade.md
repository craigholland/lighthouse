# Clean persistence provisioning

PostgreSQL 17 is the sole runtime store. Follow [provisioning](postgresql.md#provisioning)
or [Compose startup](docker.md). Alembic alone owns schema evolution; API startup
and repository construction perform no DDL.

SQLite source, direct legacy tests and schema-upgrade commands are retired.
There is no SQLite-to-PostgreSQL migration, fallback or compatibility mode. The
Owner authorized discarding existing test data, not deleting an unverified
runtime or inspecting real protected credentials.

Use fresh explicitly named PG storage, protected role files and reviewed migrations.
Initialize [OpenBao](openbao.md) separately only after Owner approval/custody, then
register accounts/projects fresh with Owner-performed live authorization and Save.
Recovery requires a coordinated PG dump/Raft snapshot pair; never copy live storage.
