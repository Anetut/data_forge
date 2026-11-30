#!/bin/sh
# Server-level roles besides the owner (POSTGRES_USER), who runs migrations and seeding.
# What each role may do is granted in the migrations, which refer to these fixed names;
# only the passwords come from the environment.
#   dataforge_app     the shop's application: reads and writes rows, never changes tables
#   dataforge_reader  the extraction pipeline: reads only
# Runs once on an empty volume. Safe to rerun; on an existing volume run it by hand:
#   docker compose exec postgres sh /docker-entrypoint-initdb.d/02-create-roles.sh
set -e

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -v app_password="${POSTGRES_APP_PASSWORD:-dataforge_app_local_only}" \
    -v reader_password="${POSTGRES_READER_PASSWORD:-dataforge_reader_local_only}" <<'SQL'
-- Create each role only if it is missing, then (re)set its password from the environment.
SELECT 'CREATE ROLE dataforge_app'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dataforge_app') \gexec
ALTER ROLE dataforge_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';

SELECT 'CREATE ROLE dataforge_reader'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dataforge_reader') \gexec
ALTER ROLE dataforge_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'reader_password';
SQL
