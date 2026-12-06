import type { Metadata } from "next";
import { CookieSettingsButton } from "@/components/cookie-consent";
import { LegalPage } from "@/components/legal-page";
import { PRIVACY_VERSION } from "@/lib/legal";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("cookies");

const COOKIES = [
  { name: "pamoq_session", purpose: "Keeps you signed in. HTTP-only, so scripts can't read it.", type: "Essential", duration: "14 days, or until you sign out" },
  { name: "pamoq_cookie_prefs", purpose: "Remembers your cookie choices.", type: "Essential", duration: "6 months" },
];

export default function CookiesPage() {
  return (
    <LegalPage
      title="Cookie policy"
      version={PRIVACY_VERSION}
      intro={<p>pamoq uses a small number of cookies, all needed for the service to work. We do not use advertising cookies or cross-site trackers.</p>}
      sections={[
        {
          id: "cookies-we-use", title: "Cookies we use",
          body: (
            <div className="overflow-x-auto rounded-xl border border-line">
              <table className="w-full min-w-[36rem] border-collapse text-left text-sm">
                <thead className="bg-surface">
                  <tr>
                    {["Cookie", "Purpose", "Type", "How long"].map((h) => (
                      <th key={h} scope="col" className="border-b border-line px-4 py-3 font-medium">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {COOKIES.map((c) => (
                    <tr key={c.name} className="border-b border-line align-top last:border-0">
                      <td className="px-4 py-3 font-mono text-xs">{c.name}</td>
                      <td className="px-4 py-3">{c.purpose}</td>
                      <td className="px-4 py-3"><span className="rounded-full bg-ok/10 px-2 py-0.5 text-xs font-medium text-ok">{c.type}</span></td>
                      <td className="px-4 py-3 text-muted">{c.duration}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ),
        },
        {
          id: "optional", title: "Optional product analytics",
          body: <p>If you enable product analytics in Cookie settings, session storage remembers which onboarding steps you have already completed in this tab for up to 24 hours. You can turn it off and clear that storage from Cookie settings.</p>,
        },
        {
          id: "control", title: "Controlling cookies",
          body: <>
            <p>You can review your choices at any time: <CookieSettingsButton className="font-medium text-accent underline-offset-2 hover:underline" />.</p>
            <p>You can also block or delete cookies in your browser settings. If you block essential cookies, you won&apos;t be able to sign in.</p>
          </>,
        },
      ]}
    />
  );
}
