CREATE TABLE model_connections (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    provider text NOT NULL CHECK (provider IN ('claude', 'chatgpt', 'groq', 'openrouter', 'gemini')),
    key_enc text NOT NULL,
    verified_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, provider)
);

ALTER TABLE tenants ADD COLUMN primary_model_provider text;
