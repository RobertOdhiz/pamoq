import type { Metadata } from "next";
import Link from "next/link";
import { DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Help: connect Google Sheets",
  "Connect a Google Sheet to pamoq privately with a service account, or with a view-only link, and keep it in sync.");

export default function Page() {
  return (
    <DocsPage
      slug="google-sheets"
      intro={<p>Connect a Google Sheet once and pamoq keeps its dashboard up to date on a schedule. You can keep the sheet private by sharing it with a <Ui>service account</Ui>, a special Google account that only pamoq uses, or simply allow anyone with the link to view it.</p>}
      sections={[
        {
          id: "which-option", title: "Private or link sharing?",
          body: (
            <table>
              <thead><tr><th scope="col"></th><th scope="col">Service account (private)</th><th scope="col">Anyone with the link</th></tr></thead>
              <tbody>
                <tr><td>Who can open the sheet</td><td>You, people you shared it with, and that one service account</td><td>Anyone who gets the link</td></tr>
                <tr><td>Setup</td><td>About 5 minutes, once per workspace</td><td>None</td></tr>
                <tr><td>Best for</td><td>Customer, sales or staff data</td><td>Data that&apos;s already public</td></tr>
              </tbody>
            </table>
          ),
        },
        {
          id: "connect", title: "Connect a sheet",
          body: (
            <>
              <Steps>
                <li>In Google Sheets, copy the address from your browser&apos;s address bar. It looks like <code>https://docs.google.com/spreadsheets/d/…/edit#gid=0</code>; the <code>gid</code> part is the tab that&apos;s open.</li>
                <li>In pamoq, click <Ui>Add data</Ui> → <Ui>Google Sheets</Ui> and paste the link.</li>
                <li>Under <Ui>How can pamoq open this sheet?</Ui> pick the private option (recommended) or <Ui>Anyone with the link can view</Ui>.</li>
                <li>For the private option, copy the email shown and, in Google Sheets, click <Ui>Share</Ui>, paste the email, choose <Ui>Viewer</Ui> and click <Ui>Send</Ui>. Viewer is enough: pamoq never edits your sheet.</li>
                <li>Choose <a href="#tabs">which tabs</a> to use (private access only).</li>
                <li>Click <Ui>Test first</Ui> to check pamoq can read it, then <Ui>Connect and build dashboard</Ui>.</li>
              </Steps>
              <Shot shot={SHOTS.sheets} />
              <Note>With private access, pamoq can use several tabs from the same spreadsheet. See <a href="#tabs">Use several tabs</a>. With “Anyone with the link”, it reads the tab that&apos;s open in the link.</Note>
            </>
          ),
        },
        {
          id: "tabs", title: "Use several tabs",
          body: (
            <>
              <p>When the sheet is shared with a service account, pamoq reads every tab and shows <Ui>Which tabs?</Ui> under the access options:</p>
              <Shot shot={SHOTS.sheetTabs} />
              <ul>
                <li><Ui>Tabs with data (recommended)</Ui>: pamoq uses every tab that looks like a table, and checks again on every sync, so a new tab (next month&apos;s) is picked up without you doing anything.</li>
                <li><Ui>Choose tabs</Ui>: tick exactly the tabs you want, including any pamoq left out.</li>
                <li><Ui>Only the tab in the link</Ui>: one tab, as before.</li>
              </ul>
              <h3>How pamoq decides a tab has data</h3>
              <p>A tab counts when it has a header row, at least two columns, at least three rows of values and most cells filled. Title rows above the header are skipped. Tabs are left out, with the reason shown, when they are:</p>
              <ul>
                <li>empty, or headers with no data yet;</li>
                <li>a single column (a list of branches, say) or only one or two rows;</li>
                <li>notes or instructions (long text in one to three columns);</li>
                <li>mostly empty, such as a printable report layout;</li>
                <li>small helper tabs named like <code>Lookup</code>, <code>Settings</code>, <code>Template</code> or <code>Read me</code>.</li>
              </ul>
              <p>Hidden tabs with data are included and marked <Ui>Hidden</Ui>. Tabs that only hold a chart are skipped.</p>
              <h3>Tabs with the same columns</h3>
              <p>If several tabs have the same columns (one per month, branch or salesperson), tick <Ui>Combine tabs that have the same columns into one dataset</Ui>. pamoq stacks them into one dataset with a <Ui>Sheet tab</Ui> column saying where each row came from, so you can ask “sales by month” across all of them. Columns are matched by name, so their order can differ between tabs.</p>
              <p>Otherwise each tab becomes its own dataset, named after the connection and the tab, such as “Shop · orders”. To relate different tabs, such as orders and products, use the <Link href="/docs/compare">Compare</Link> page.</p>
              <Note>Each dataset gets its own dashboard. On the first sync they appear one by one as their dashboards are built.</Note>
            </>
          ),
        },
        {
          id: "service-account", title: "Create a service account (once per workspace)",
          body: (
            <>
              <p>You need a Google account and a Google Cloud project. Both are free for this use; no billing is needed to read sheets.</p>
              <Steps>
                <li>Open <a href="https://console.cloud.google.com/" rel="noopener noreferrer" target="_blank">console.cloud.google.com</a> and create a project, for example “pamoq” (top bar → project picker → <Ui>New project</Ui>).</li>
                <li>Turn on the Sheets API: <Ui>APIs &amp; Services → Library</Ui>, search for <Ui>Google Sheets API</Ui>, click <Ui>Enable</Ui>.</li>
                <li>Create the account: <Ui>IAM &amp; Admin → Service accounts → Create service account</Ui>. Give it a name such as “pamoq-reader”. Skip the optional roles; it needs none.</li>
                <li>Create a key: open the new account → <Ui>Keys → Add key → Create new key → JSON</Ui>. A small <code>.json</code> file downloads. Keep it safe: it works like a password for that account.</li>
                <li>In pamoq, open <Ui>Settings → Google access</Ui> (or the private option on the Google Sheets form) and upload the file.</li>
              </Steps>
              <Shot shot={SHOTS.serviceAccount} />
              <ul>
                <li>pamoq checks the key with Google, stores it encrypted and never shows it again.</li>
                <li>Your organisation may block new keys (“Service account key creation is disabled”). Ask your Google Workspace admin to allow it for this project.</li>
                <li>To stop pamoq reading a sheet, remove the service account from the sheet&apos;s sharing, or remove the account in <Ui>Settings → Google access</Ui>. You can also delete the key in Google Cloud.</li>
              </ul>
            </>
          ),
        },
        {
          id: "troubleshooting", title: "If something goes wrong",
          body: (
            <table>
              <thead><tr><th scope="col">pamoq says</th><th scope="col">What to do</th></tr></thead>
              <tbody>
                <tr><td>“pamoq can&apos;t open this sheet yet. Share it with …”</td><td>Share the sheet with that exact email as a Viewer, then try again.</td></tr>
                <tr><td>“The Google Sheets API is turned off for this service account&apos;s project”</td><td>Enable the Google Sheets API for the project the key belongs to (step 2 above). It can take a minute to apply.</td></tr>
                <tr><td>“Google didn&apos;t accept this service account”</td><td>The key was deleted or disabled. Create a new key and add it again.</td></tr>
                <tr><td>“That doesn&apos;t look like a Google Sheets link”</td><td>Copy the address of the sheet itself (docs.google.com/spreadsheets/…), not a Drive folder or a shortened link.</td></tr>
                <tr><td>“Either set sharing to Anyone with the link can view…”</td><td>You chose link sharing but the sheet is private. Change its sharing, or use the private option.</td></tr>
              </tbody>
            </table>
          ),
        },
        {
          id: "after", title: "After connecting",
          body: (
            <p>pamoq syncs the sheet every 6 hours by default and applies the same <Link href="/docs/cleaning">cleaning</Link> as uploads. Every sync&apos;s fixes are listed on the dataset&apos;s <Ui>What was cleaned</Ui> tab. Change how often it syncs in <Link href="/docs/syncing">Keeping data up to date</Link>.</p>
          ),
        },
      ]}
    />
  );
}
