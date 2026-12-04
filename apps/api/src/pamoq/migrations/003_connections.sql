-- Linked platforms (Google Sheets, Stripe, any JSON/CSV URL). Secrets are encrypted by the Vault
-- and never returned to the browser; secret_hint is e.g. "rk_live_…4f2a" so users can tell keys apart.
CREATE TABLE connections (
    id               uuid PRIMARY KEY,
    tenant_id        uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind             text NOT NULL,                 -- google_sheets | stripe | url
    name             text NOT NULL,
    config           jsonb NOT NULL DEFAULT '{}',   -- non-secret settings (sheet link, URL, ...)
    secret_enc       text,
    secret_hint      text,
    table_prefix     text NOT NULL,                 -- tables land as <prefix>_<resource>
    status           text NOT NULL DEFAULT 'new',   -- new | syncing | ok | error
    detail           text,
    sync_every_hours integer NOT NULL DEFAULT 6,    -- 0 = manual only
    last_sync_at     timestamptz,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, table_prefix)
);

ALTER TABLE datasets ADD COLUMN connection_id uuid REFERENCES connections(id) ON DELETE CASCADE;
CREATE INDEX datasets_connection_idx ON datasets(connection_id);
