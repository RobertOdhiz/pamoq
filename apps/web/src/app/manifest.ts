import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "pamoq",
    short_name: "pamoq",
    description: "Turn your data into clear answers.",
    start_url: "/app",
    display: "standalone",
    background_color: "#100e22",
    theme_color: "#100e22",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
