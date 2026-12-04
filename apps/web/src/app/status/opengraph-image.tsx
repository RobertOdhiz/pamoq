import { ogImage, OG_SIZE } from "@/lib/og";

export const alt = "pamoq system status";
export const size = OG_SIZE;
export const contentType = "image/png";

export default function Image() {
  return ogImage({ eyebrow: "Status", title: "pamoq system status", subtitle: "Live health of the database, analytics engine and AI model." });
}
