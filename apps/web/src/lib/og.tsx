// Link-preview images (Open Graph / Twitter) in pamoq's look, generated per page at build time.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ImageResponse } from "next/og";

export const OG_SIZE = { width: 1200, height: 630 };

const mark = `data:image/svg+xml;base64,${readFileSync(join(process.cwd(), "src/app/icon.svg")).toString("base64")}`;

export function ogImage({ eyebrow, title, subtitle }: { eyebrow?: string; title: string; subtitle?: string }) {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between", background: "#111111", color: "#ededed", padding: "72px 80px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- satori renders plain <img> */}
          <img src={mark} width={64} height={64} alt="" />
          <div style={{ display: "flex", fontSize: 44, letterSpacing: -1.5 }}>
            pamoq<span style={{ color: "#818cf8" }}>.</span>
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 20, maxWidth: 980 }}>
          {/* Text in plain blocks: flex text containers space words unevenly in satori */}
          {eyebrow && <div style={{ display: "block", fontSize: 28, color: "#818cf8", letterSpacing: 1, textTransform: "uppercase" }}>{eyebrow}</div>}
          <div style={{ display: "block", fontSize: 68, lineHeight: 1.1, letterSpacing: -2 }}>{title}</div>
          {subtitle && <div style={{ display: "block", fontSize: 32, lineHeight: 1.35, color: "#a0a0a0" }}>{subtitle}</div>}
        </div>
        <div style={{ display: "flex", height: 6, width: 160, borderRadius: 3, background: "#818cf8" }} />
      </div>
    ),
    OG_SIZE,
  );
}
