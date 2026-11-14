import { connection } from "next/server";

const API = process.env.API_URL_INTERNAL ?? "http://localhost:8000";

// Proxies the pamoq API health check so the browser never talks to internal services directly.
export async function GET() {
  await connection();
  try {
    const res = await fetch(`${API}/health`, { signal: AbortSignal.timeout(8000) });
    return Response.json(await res.json(), { status: res.status });
  } catch {
    return Response.json({ status: "unreachable", services: {} }, { status: 503 });
  }
}
