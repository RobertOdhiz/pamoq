CREATE TABLE workspace_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    reference uuid NOT NULL DEFAULT gen_random_uuid(),
    level text NOT NULL CHECK (level IN ('info', 'warning', 'error')),
    category text NOT NULL,
    event text NOT NULL,
    operation text,
    status_code integer,
    elapsed_ms integer,
    resource_id uuid,
    affected_count integer
);

CREATE INDEX workspace_logs_tenant_idx ON workspace_logs (tenant_id, id DESC);
CREATE INDEX workspace_logs_reference_idx ON workspace_logs (tenant_id, reference);
CREATE INDEX workspace_logs_retention_idx ON workspace_logs (created_at);
