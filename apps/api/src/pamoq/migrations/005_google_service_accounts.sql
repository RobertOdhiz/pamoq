-- Google service accounts a workspace adds to read private sheets (users share sheets with the email).
CREATE TABLE google_service_accounts (
    id           uuid PRIMARY KEY,
    tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    label        text NOT NULL,
    client_email text NOT NULL,
    key_enc      text NOT NULL,          -- encrypted JSON key; never returned by the API
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, client_email)
);
