-- Users retain their original workspace as their owned workspace.
CREATE TABLE workspace_members (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    joined_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, user_id)
);
CREATE INDEX workspace_members_user_idx ON workspace_members (user_id);

CREATE TABLE workspace_invitations (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email text NOT NULL,
    expires_at timestamptz NOT NULL,
    UNIQUE (tenant_id, email)
);
CREATE INDEX workspace_invitations_email_idx ON workspace_invitations (email);

ALTER TABLE sessions ADD COLUMN active_tenant_id uuid REFERENCES tenants(id) ON DELETE SET NULL;
CREATE INDEX sessions_active_workspace_idx ON sessions (active_tenant_id) WHERE active_tenant_id IS NOT NULL;
