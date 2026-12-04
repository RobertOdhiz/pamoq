import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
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
const DESCRIPTION =
  "Upload a spreadsheet or connect your tools. pamoq builds dashboards and answers your questions in plain language.";

// Pages set their own `title`; images come from each route's opengraph-image / twitter-image
export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: "pamoq: understand your data without writing code", template: "%s · pamoq" },
  description: DESCRIPTION,
  applicationName: "pamoq",
  keywords: ["data analysis", "dashboards", "business intelligence", "spreadsheets", "AI analytics", "Africa"],
  openGraph: { type: "website", siteName: "pamoq", locale: "en", description: DESCRIPTION },
  twitter: { card: "summary_large_image", description: DESCRIPTION },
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
