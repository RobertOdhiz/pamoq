-- Keep the invitation confirmation available while the recipient remains a member.
CREATE TABLE workspace_invitation_receipts (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL,
    user_id uuid NOT NULL,
    FOREIGN KEY (tenant_id, user_id) REFERENCES workspace_members (tenant_id, user_id) ON DELETE CASCADE
);
CREATE INDEX workspace_invitation_receipts_member_idx ON workspace_invitation_receipts (tenant_id, user_id);
