-- pamoq application schema (database: pamoq_app)

CREATE TABLE tenants (
    id                     uuid PRIMARY KEY,
    slug                   text NOT NULL UNIQUE,      -- warehouse schema name, e.g. t_3f9a1c0d2b4e
    name                   text NOT NULL,
    ro_password_enc        text NOT NULL,             -- encrypted password of the tenant's read-only role
    metabase_database_id   integer,
    metabase_collection_id integer,
    created_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
    id            uuid PRIMARY KEY,
    tenant_id     uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email         text NOT NULL UNIQUE,
    name          text NOT NULL,
    password_hash text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,                      -- sha256 of the cookie value; the raw token is never stored
    user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sessions_user_id_idx ON sessions(user_id);

CREATE TABLE datasets (
    id                    uuid PRIMARY KEY,
    tenant_id             uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name                  text NOT NULL,              -- display name, e.g. "Sales 2025"
    table_name            text NOT NULL,              -- table in the tenant schema
    source                text NOT NULL,              -- upload | connector
    status                text NOT NULL,              -- loading | analysing | building | ready | error
    detail                text,
    row_count             integer,
    columns               jsonb NOT NULL DEFAULT '[]',
    metabase_table_id     integer,
    metabase_dashboard_id integer,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, table_name)
);
CREATE INDEX datasets_tenant_idx ON datasets(tenant_id, created_at DESC);
