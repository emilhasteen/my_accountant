#!/bin/sh
# Runs once, when the database is empty. The migrations do the rest as `owner`. The login of
# the fetch from Fortnox, `sync_login`, is made by uppdatera.
set -eu
psql -v ON_ERROR_STOP=1 -q -U postgres -d bok <<'SQL'
\getenv app_password DB_APP_PASSWORD
\getenv owner_password DB_OWNER_PASSWORD
CREATE ROLE app NOLOGIN;
CREATE ROLE sync NOLOGIN;
CREATE ROLE app_login LOGIN PASSWORD :'app_password' IN ROLE app;
CREATE ROLE owner LOGIN PASSWORD :'owner_password' CREATEROLE;
ALTER DATABASE bok OWNER TO owner;
SQL
