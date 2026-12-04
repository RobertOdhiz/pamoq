import { ogImage, OG_SIZE } from "@/lib/og";

export const alt = "A private pamoq workspace";
export const size = OG_SIZE;
export const contentType = "image/png";

export default function Image() {
  return ogImage({ eyebrow: "Private workspace", title: "A pamoq workspace", subtitle: "Sign in to see these dashboards and answers." });
}
