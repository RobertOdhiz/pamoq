import { ogImage, OG_SIZE } from "@/lib/og";

export const alt = "Sign in to pamoq";
export const size = OG_SIZE;
export const contentType = "image/png";

export default function Image() {
  return ogImage({ eyebrow: "Welcome back", title: "Sign in to your pamoq workspace.", subtitle: "Your dashboards and answers, right where you left them." });
}
