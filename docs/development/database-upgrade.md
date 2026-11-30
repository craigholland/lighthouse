# Retained legacy SQLite upgrade source

## Operator procedure

The active runtime now uses [PostgreSQL 17 and Alembic](postgresql.md#provisioning).
There is no supported SQLite runtime selection or SQLite-to-PostgreSQL data
migration. Provision a fresh explicitly selected PostgreSQL database; startup
never upgrades either storage implementation.

The existing SQLite adapter, record repositories, schema recognizers and
`upgrade_database.py` remain only to preserve direct legacy source/tests until
the separately authorized Pass 3 retirement. Their historical file upgrade path
is not a current application setup procedure. Do not run it against Owner data
as part of this increment. Existing databases and protected credentials are not
reused or modified by PostgreSQL verification.
