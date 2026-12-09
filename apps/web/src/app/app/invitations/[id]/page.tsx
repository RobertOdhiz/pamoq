import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { InvitationView } from "@/components/views/invitation-view";

export const metadata: Metadata = { title: "Workspace invitation" };

async function Invitation({ params }: PageProps<"/app/invitations/[id]">) {
  await connection();
  const { id } = await params;
  return <InvitationView key={id} id={id} />;
}

export default function Page(props: PageProps<"/app/invitations/[id]">) {
  return <Suspense fallback={null}><Invitation {...props} /></Suspense>;
}
