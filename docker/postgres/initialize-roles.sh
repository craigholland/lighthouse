#!/bin/sh
# Official PostgreSQL init hook, sourced once as postgres on an empty data volume.
# Files are bound locally; no password enters shell/psql arguments or SQL literals.
set -eu
if ! psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --no-psqlrc \
    --set ON_ERROR_STOP=1 >/dev/null 2>&1 <<'SQL'
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_error_verbosity = 'terse';
BEGIN;
REVOKE ALL ON DATABASE lighthousedb FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE ROLE lighthouse_migrate LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
CREATE ROLE lighthouse_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
DO $roles$
DECLARE
    migration_raw text := pg_read_file('/run/secrets/migrate_password');
    runtime_raw text := pg_read_file('/run/secrets/runtime_password');
    migration_secret text := rtrim(migration_raw, E'\r\n');
    runtime_secret text := rtrim(runtime_raw, E'\r\n');
BEGIN
    IF migration_secret = '' OR runtime_secret = ''
        OR octet_length(migration_raw) > 4098 OR octet_length(runtime_raw) > 4098
        OR octet_length(migration_secret) > 4096 OR octet_length(runtime_secret) > 4096
        OR migration_secret ~ E'[\r\n]' OR runtime_secret ~ E'[\r\n]' THEN
        RAISE EXCEPTION 'Database role secret is invalid';
    END IF;
    EXECUTE format('ALTER ROLE lighthouse_migrate PASSWORD %L', migration_secret);
    EXECUTE format('ALTER ROLE lighthouse_runtime PASSWORD %L', runtime_secret);
END
$roles$;
GRANT CONNECT ON DATABASE lighthousedb TO lighthouse_migrate, lighthouse_runtime;
GRANT USAGE, CREATE ON SCHEMA public TO lighthouse_migrate;
GRANT USAGE ON SCHEMA public TO lighthouse_runtime;
GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO lighthouse_runtime;
COMMIT;
SQL
then
    echo 'Lighthouse database role initialization failed; inspect private configuration.' >&2
    exit 1
fi
touch "$PGDATA/.lighthouse-roles-ready"
echo 'Lighthouse database roles initialized; application schema remains Alembic-owned.'
