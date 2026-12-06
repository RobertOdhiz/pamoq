import type { Metadata } from "next";
import Link from "next/link";
import { DocTable, DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { DOC_GROUPS, SHOTS, docHref } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("docs");

export default function Page() {
  return (
    <DocsPage
      slug=""
      intro={<p>pamoq turns a spreadsheet, a Google Sheet, an API or your own database into a dashboard you can ask questions of in plain words. This guide shows where everything is, with screenshots from the app. You can also <Link href="/demo" className="font-medium text-accent hover:underline">explore a sample dashboard</Link>.</p>}
      sections={[
        {
          id: "four-steps", title: "From your data to answers in four steps",
          body: (
            <Steps>
              <li><Ui>Create a free account</Ui> at <Link href="/signup">Sign up</Link>. Continue with Google or a one-time email link, then accept the terms to finish creating your account.</li>
              <li><Ui>Add data</Ui>: upload a CSV or Excel file, connect a Google Sheet, link a web address or API, or connect a database read-only. See the guides below.</li>
              <li><Ui>Check what pamoq tidied.</Ui> For uploads you see every fix before anything is saved and can switch any of them off.</li>
              <li><Ui>Read your dashboard and ask questions</Ui> such as “Which branch sold the most last month?”. Pin answers you want to keep.</li>
            </Steps>
          ),
        },
        {
          id: "find-your-way", title: "Find your way around",
          body: (
            <>
              <p>Every page has the same bar at the top. <Ui>Your data</Ui> lists your datasets; open one to see its dashboard.</p>
              <Shot shot={SHOTS.home} />
              <p>Your name, email and workspace live in the menu under your initials, together with shortcuts to your profile and settings.</p>
              <Shot shot={SHOTS.account} />
              <Note>Keyboard users: press <Ui>⌘K</Ui> (Mac) or <Ui>Ctrl+K</Ui> (Windows) anywhere to search datasets, connections and settings. Every control can be reached with Tab.</Note>
            </>
          ),
        },
        {
          id: "ways-to-add-data", title: "Ways to bring in data",
          body: (
            <DocTable>
              <thead><tr><th scope="col">Your data is in…</th><th scope="col">Use</th><th scope="col">Stays up to date?</th></tr></thead>
              <tbody>
                <tr><td>A CSV or Excel file on your computer</td><td><Link href="/docs/upload">Upload a file</Link></td><td>No, upload again to refresh</td></tr>
                <tr><td>A Google Sheet</td><td><Link href="/docs/google-sheets">Google Sheets</Link></td><td>Yes, on a schedule you choose</td></tr>
                <tr><td>One web address that returns CSV or JSON</td><td><Link href="/docs/apis#json-or-csv-link">JSON or CSV link</Link></td><td>Yes</td></tr>
                <tr><td>An API with several endpoints (orders, customers…)</td><td><Link href="/docs/apis#api-with-routes">API with routes</Link></td><td>Yes</td></tr>
                <tr><td>A PostgreSQL, MySQL, MariaDB or MongoDB database</td><td><Link href="/docs/databases">Connect a database</Link></td><td>Yes: read live (nothing copied) or copied on a schedule</td></tr>
              </tbody>
            </DocTable>
          ),
        },
        {
          id: "all-topics", title: "All help topics",
          body: (
            <div className="grid gap-3 sm:grid-cols-2">
              {DOC_GROUPS.filter((group) => group.pages.some((page) => page.slug)).map((group) => (
                <div key={group.title} className="rounded-xl border border-line bg-surface p-4">
                  <h3>{group.title}</h3>
                  <ul className="mt-3 space-y-3">
                    {group.pages.map((page) => (
                      <li key={page.slug}>
                        <Link href={docHref(page.slug)} className="font-medium">{page.title}</Link>
                        <p className="mt-1 text-sm text-muted">{page.description}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          ),
        },
        {
          id: "your-data-is-safe", title: "Your data stays yours",
          body: (
            <ul>
              <li>Each workspace has its own private storage. Questions run with read-only access and can never change your data.</li>
              <li>Keys, tokens, passwords and service-account files are stored encrypted and never shown again.</li>
              <li>You can download everything or delete your account at any time from <Ui>Settings → Privacy &amp; data</Ui>. See the <Link href="/privacy">Privacy policy</Link>.</li>
            </ul>
          ),
        },
      ]}
    />
  );
}
