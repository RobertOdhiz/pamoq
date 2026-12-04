import { ogImage, OG_SIZE } from "@/lib/og";

export const alt = "Create a pamoq account";
export const size = OG_SIZE;
export const contentType = "image/png";

export default function Image() {
  return ogImage({ eyebrow: "Free to start", title: "See your first dashboard in about a minute.", subtitle: "Drop in a spreadsheet and pamoq builds the charts for you." });
}
