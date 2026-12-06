#!/bin/sh
# Official PostgreSQL init hook; invoked only on a new data volume.
# Files are bound locally; no password enters shell/psql arguments.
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
CREATE ROLE lighthouse_backend LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
CREATE ROLE lighthouse_node LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
DO $roles$
DECLARE
    account text;
    raw text;
    secret text;
BEGIN
    FOREACH account IN ARRAY ARRAY['backend', 'node', 'migrate'] LOOP
        raw := pg_read_file('/run/secrets/' || account || '_password', 0, 4099);
        secret := rtrim(raw, E'\r\n');
        IF secret = '' OR octet_length(raw) > 4098
            OR octet_length(secret) > 4096 OR secret ~ E'[\r\n]' THEN
            RAISE EXCEPTION 'Database role secret is invalid';
        END IF;
        EXECUTE format('ALTER ROLE %I PASSWORD %L', 'lighthouse_' || account, secret);
    END LOOP;
END
$roles$;
GRANT CONNECT ON DATABASE lighthousedb TO lighthouse_migrate, lighthouse_backend, lighthouse_node;
GRANT USAGE, CREATE ON SCHEMA public TO lighthouse_migrate;
GRANT USAGE ON SCHEMA public TO lighthouse_backend, lighthouse_node;
COMMIT;
SQL
then
    echo 'Lighthouse database role initialization failed; inspect private configuration.' >&2
    exit 1
fi
touch "$PGDATA/.lighthouse-roles-ready"
echo 'Lighthouse database roles initialized; application schema remains Alembic-owned.'
