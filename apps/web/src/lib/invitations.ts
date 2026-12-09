export const invitationPath = (id: string) => `/app/invitations/${id}`;

export type WorkspaceInvitation = {
  status: "pending" | "accepted";
  workspace_id: string;
  workspace: string;
  expires_at: string | null;
};
