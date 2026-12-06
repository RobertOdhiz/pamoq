import { pageMetadata } from "@/lib/metadata";
import type { Metadata } from "next";
import { cookies } from "next/headers";
import { connection } from "next/server";
import { Suspense } from "react";
import { DatasetView } from "@/components/views/dataset-view";

const API = process.env.API_URL_INTERNAL ?? "http://localhost:8000";

// The tab shows the dataset's name for its owner. Link previews (fetched without the owner's
// session) get the generic private-workspace card, so dataset names never leak through shared links.
export async function generateMetadata({ params }: PageProps<"/app/datasets/[id]">): Promise<Metadata> {
  const { id } = await params;
  const session = (await cookies()).get("pamoq_session")?.value;
  const preview = pageMetadata("dashboard");
  if (!session) return preview;
  try {
    const res = await fetch(`${API}/datasets/${id}`, {
      headers: { cookie: `pamoq_session=${session}` },
      signal: AbortSignal.timeout(3000),
    });
    if (!res.ok) return preview;
    const ds: { name: string } = await res.json();
    return { ...preview, title: ds.name };
  } catch {
    return preview;
  }
}

// The title depends on who is signed in, so this page renders per request
async function RequestTime() {
  await connection();
  return null;
}

export const instant = false;

export default function Page() {
  return (
    <>
      <Suspense fallback={null}><RequestTime /></Suspense>
      <DatasetView />
    </>
  );
}
