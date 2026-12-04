import { ogImage, OG_SIZE } from "@/lib/og";

export const alt = "pamoq: understand your data without writing code";
export const size = OG_SIZE;
export const contentType = "image/png";

export default function Image() {
  return ogImage({ eyebrow: "Data analysis for everyone", title: "Understand your data without writing a line of code.", subtitle: "Upload a spreadsheet or connect your tools. Get dashboards and plain-language answers." });
}
