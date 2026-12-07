# Clean persistence provisioning

PostgreSQL 17 is the sole runtime store. Follow [provisioning](postgresql.md#provisioning)
or [Compose startup](docker.md). Alembic alone owns schema evolution; API startup
and repository construction perform no DDL.

SQLite source, direct legacy tests and schema-upgrade commands are retired.
There is no SQLite-to-PostgreSQL migration, fallback or compatibility mode. The
Owner authorized discarding existing test data, not deleting an unverified
runtime or inspecting real protected credentials.

Use fresh explicitly named PG storage, protected role files and reviewed migrations.
Provision [local credential storage](credential-storage.md) separately, then
register accounts/projects fresh with Owner-performed live authorization and Save.
For recovery, use the [PostgreSQL backup and restore procedure](postgresql.md#backup-and-restore).
Keep ciphertext and its installation key protected separately; do not copy live
storage or automatically roll back GitHub tokens.
