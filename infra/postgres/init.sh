#!/bin/bash
# Runs once, when the Postgres volume is first created.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<-SQL
  -- Metabase's own application database (its settings, users, saved questions)
  CREATE ROLE metabase LOGIN PASSWORD '${METABASE_DB_PASSWORD}';
  CREATE DATABASE metabase OWNER metabase;

  -- pamoq's own data: users, tenants, encrypted credentials
  CREATE DATABASE pamoq_app OWNER ${POSTGRES_USER};

  -- Customer data: one schema + roles per tenant, created by the api
  CREATE DATABASE pamoq_warehouse OWNER ${POSTGRES_USER};
SQL

# Tenant roles must never be able to connect to pamoq's or Metabase's own databases.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<-SQL
  REVOKE CONNECT ON DATABASE pamoq_app FROM PUBLIC;
  REVOKE CONNECT ON DATABASE metabase FROM PUBLIC;
  REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
SQL

# Nobody gets to create objects in the warehouse's public schema; tenants get their own schemas.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname pamoq_warehouse <<-SQL
  REVOKE ALL ON SCHEMA public FROM PUBLIC;
  REVOKE ALL ON DATABASE pamoq_warehouse FROM PUBLIC;
SQL
