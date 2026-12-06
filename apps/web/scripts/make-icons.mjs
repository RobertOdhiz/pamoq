// Generates every icon from the single source mark (src/app/icon.svg):
//   src/app/favicon.ico          16/32/48 px (PNG-in-ICO, supported by all modern browsers)
//   src/app/apple-icon.png       180 px (iOS home screen)
//   public/icon-192.png, icon-512.png            (web app manifest)
//   public/icon-maskable-512.png (Android adaptive icon: mark inside the safe zone)
// Run after changing the logo:  npm run icons

import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { ImageResponse } from "next/og.js";

const root = fileURLToPath(new URL("..", import.meta.url));
const svg = await readFile(`${root}src/app/icon.svg`, "utf8");
const dataUri = `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`;

async function png(size, { padding = 0, background } = {}) {
  const inner = size - padding * 2;
  const img = new ImageResponse(
    {
      type: "div",
      props: {
        style: { width: size, height: size, display: "flex", alignItems: "center", justifyContent: "center", background: background ?? "transparent" },
        children: { type: "img", props: { src: dataUri, width: inner, height: inner } },
      },
    },
    { width: size, height: size },
  );
  return Buffer.from(await img.arrayBuffer());
}

// ICO container holding PNG images (Vista+ format)
function ico(images) {
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(images.length, 4);
  const entries = [];
  let offset = 6 + 16 * images.length;
  for (const { size, data } of images) {
    const e = Buffer.alloc(16);
    e.writeUInt8(size >= 256 ? 0 : size, 0);
    e.writeUInt8(size >= 256 ? 0 : size, 1);
    e.writeUInt8(0, 2);
    e.writeUInt8(0, 3);
    e.writeUInt16LE(1, 4);
    e.writeUInt16LE(32, 6);
    e.writeUInt32LE(data.length, 8);
    e.writeUInt32LE(offset, 12);
    offset += data.length;
    entries.push(e);
  }
  return Buffer.concat([header, ...entries, ...images.map((i) => i.data)]);
}

const out = {
  "src/app/apple-icon.png": await png(180),
  "public/icon-192.png": await png(192),
  "public/icon-512.png": await png(512),
  // Maskable icons get cropped to a circle/squircle: keep the mark within the central 80%
  "public/icon-maskable-512.png": await png(512, { padding: 52, background: "#100e22" }),
  "src/app/favicon.ico": ico(await Promise.all([16, 32, 48].map(async (size) => ({ size, data: await png(size) })))),
};
for (const [path, data] of Object.entries(out)) {
  await writeFile(`${root}${path}`, data);
  console.log(`${path}  ${data.length.toLocaleString()} bytes`);
}
