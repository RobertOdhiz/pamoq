import type { Metadata } from "next";
import Link from "next/link";
import { DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Help: keeping data up to date",
  "Choose how often pamoq syncs your Google Sheets, links and APIs, set your time zone, and sync on demand.");

export default function Page() {
  return (
    <DocsPage
      slug="syncing"
      intro={<p>Connected data (Google Sheets, links, APIs and database replicas) refreshes on its own. You choose how often, and you can sync any time.</p>}
      sections={[
        {
          id: "schedule", title: "Choose a schedule",
          body: (
            <>
              <Steps>
                <li>Open <Ui>Connections</Ui> in the top bar, or click <Ui>Change schedule</Ui> on a connected dataset&apos;s page.</li>
                <li>Click <Ui>Schedule</Ui> on the connection.</li>
                <li>Pick one option, then <Ui>Save schedule</Ui>.</li>
              </Steps>
              <Shot shot={SHOTS.schedule} />
              <ul>
                <li><Ui>Repeat automatically</Ui>: every few hours, around the clock. New connections start at every 6 hours. <Link href="/docs/databases#replica">Database replicas</Link> can also sync every 5, 15 or 30 minutes, because they only read what changed.</li>
                <li><Ui>At set times</Ui>: for example 08:00 and 17:30 on weekdays, ready before your morning meeting.</li>
                <li><Ui>Only when I click Sync now</Ui>: nothing runs on its own.</li>
              </ul>
            </>
          ),
        },
        {
          id: "time-zone", title: "Set your time zone",
          body: (
            <p>Set times use your workspace&apos;s time zone. Change it in <Ui>Settings → Workspace</Ui>; pamoq offers your browser&apos;s time zone with one click. All schedules are also listed in <Ui>Settings → Sync schedules</Ui>.</p>
          ),
        },
        {
          id: "what-a-sync-reads", title: "What each sync reads",
          body: (
            <table>
              <thead><tr><th scope="col">Source</th><th scope="col">Each sync</th></tr></thead>
              <tbody>
                <tr><td>Google Sheets, CSV links</td><td>Downloads the data. If it&apos;s exactly what the last sync loaded, nothing is reloaded or re-analysed.</td></tr>
                <tr><td>JSON links and APIs</td><td>Every page again, or <Link href="/docs/apis#incremental">only new and changed records</Link> if you set that up.</td></tr>
                <tr><td>Database replicas</td><td>Only what changed: <Link href="/docs/databases#replica">see how</Link>.</td></tr>
                <tr><td>Live databases</td><td>Nothing is copied; the sync only checks for new tables and columns.</td></tr>
              </tbody>
            </table>
          ),
        },
        {
          id: "sync-now", title: "Sync now",
          body: (
            <>
              <p>Click <Ui>Sync now</Ui> on a connection, or on the dataset&apos;s page. When many syncs are due at once they wait in a short queue, and the connection shows “waiting to sync” until its turn.</p>
              <Note>Dashboards and questions always read the latest synced data; there&apos;s nothing to rebuild after a sync. If a sync fails, the connection shows the reason. Common causes are a revoked key or a sheet that&apos;s no longer shared (see <Link href="/docs/google-sheets#troubleshooting">Google Sheets</Link> and <Link href="/docs/apis#troubleshooting">APIs</Link>).</Note>
            </>
          ),
        },
      ]}
    />
  );
}
