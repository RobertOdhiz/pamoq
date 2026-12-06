import { analyticsAllowed, ONBOARDING_EVENTS } from "@/lib/onboarding";

export async function POST(request: Request) {
  if (request.headers.get("sec-fetch-site") !== "same-origin" || !analyticsAllowed(request.headers.get("cookie") ?? "")) {
    return new Response(null, { status: 204 });
  }

  const length = Number(request.headers.get("content-length"));
  if (!Number.isInteger(length) || length <= 0 || length > 256) return new Response(null, { status: 400 });
  const data = await request.json().catch(() => null);
  if (!data || !ONBOARDING_EVENTS.includes(data.event)
      || !Number.isInteger(data.seconds) || data.seconds < 0 || data.seconds >= 86_400
      || typeof data.afterDemo !== "boolean") {
    return new Response(null, { status: 400 });
  }

  console.info("pamoq.onboarding", JSON.stringify({ event: data.event, seconds: data.seconds, afterDemo: data.afterDemo }));
  return new Response(null, { status: 204 });
}
