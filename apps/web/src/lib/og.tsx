import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ImageResponse } from "next/og";
import { OG_SIZE, type ShareCard } from "@/lib/metadata";

const mark = `data:image/svg+xml;base64,${readFileSync(join(process.cwd(), "src/app/icon.svg")).toString("base64")}`;
const bars = [65, 109, 89, 143, 183];

export function ogImage({ category, title, description }: ShareCard) {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "radial-gradient(ellipse at 88% 52%, #403376, #181332 54%, #100e22)", color: "#f8f6ff", padding: "64px 70px", position: "relative", overflow: "hidden" }}>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", width: 710 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 15 }}>
            {/* eslint-disable-next-line @next/next/no-img-element -- ImageResponse renders plain images */}
            <img src={mark} width={60} height={60} alt="" />
            <div style={{ display: "flex", alignItems: "baseline", fontSize: 38, fontWeight: 700, letterSpacing: -1.5 }}>
              pamoq<span style={{ color: "#b8a5ff" }}>.</span>
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ display: "block", fontSize: 22, color: "#c4b6ff", fontWeight: 700 }}>{category}</div>
            <div style={{ display: "block", fontSize: 66, fontWeight: 700, lineHeight: 1.04, letterSpacing: -2.8 }}>{title}</div>
            <div style={{ display: "block", fontSize: 27, lineHeight: 1.3, color: "#d4cdea" }}>{description}</div>
          </div>
        </div>
        <div style={{ position: "absolute", right: 52, top: 145, width: 292, height: 324, display: "flex", borderRadius: 28, border: "1px solid #8977c8", background: "#342858", transform: "rotate(-10deg)" }} />
        <div style={{ position: "absolute", right: 67, top: 125, width: 292, height: 324, display: "flex", flexDirection: "column", justifyContent: "space-between", padding: 28, borderRadius: 28, border: "1px solid #9a86d9", background: "linear-gradient(145deg, #44366c, #211a3c)", transform: "rotate(-10deg)" }}>
          <div style={{ display: "flex", gap: 7 }}>
            {["#bba8ff", "#9580dd", "#69569d"].map((color) => <div key={color} style={{ width: 9, height: 9, borderRadius: 5, background: color }} />)}
          </div>
          <div style={{ display: "flex", alignItems: "flex-end", gap: 13, paddingBottom: 12, borderBottom: "1px solid #a190d6" }}>
            {bars.map((height, index) => (
              <div key={height} style={{ height, width: 32, borderRadius: 6, background: index === 4 ? "linear-gradient(0deg, #8b6dea, #ede0ff)" : "linear-gradient(0deg, #6e56b3, #bea8ff)" }} />
            ))}
          </div>
        </div>
      </div>
    ),
    OG_SIZE,
  );
}
