import { SHARE_CARDS } from "@/lib/metadata";
import { ogImage } from "@/lib/og";

export function generateStaticParams() {
  return Object.keys(SHARE_CARDS).map((card) => ({ card }));
}

export async function GET(_request: Request, { params }: RouteContext<"/share/[card]/card.png">) {
  const { card } = await params;
  if (!Object.hasOwn(SHARE_CARDS, card)) return new Response(null, { status: 404 });
  return ogImage(SHARE_CARDS[card]);
}
