import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { pageMetadata } from "@/lib/metadata";
import { CookieConsent } from "@/components/cookie-consent";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";
const homeMetadata = pageMetadata("home");

export const metadata: Metadata = {
  ...homeMetadata,
  metadataBase: new URL(SITE),
  title: { default: "pamoq · Turn your data into clear answers", template: "%s · pamoq" },
  applicationName: "pamoq",
  keywords: ["data analysis", "dashboards", "business intelligence", "spreadsheets", "AI analytics", "Africa"],
  appleWebApp: { title: "pamoq", statusBarStyle: "black-translucent" },
  formatDetection: { telephone: false },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f7f7f5" },
    { media: "(prefers-color-scheme: dark)", color: "#111111" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col font-sans">
        <a href="#main" className="skip-link">Skip to content</a>
        {children}
        <CookieConsent />
      </body>
    </html>
  );
}
