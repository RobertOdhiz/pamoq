import type { Metadata } from "next";
import Link from "next/link";
import { DocsPage, Note, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Help: what pamoq cleans",
  "The fixes pamoq makes to incoming data, from stray spaces to misplaced values, and how to review or undo them.");

export default function Page() {
  return (
    <DocsPage
      slug="cleaning"
      intro={<p>Spreadsheets kept by hand drift: “Nairobi”, “nairobi ” and “NAIROBI” become three branches, amounts arrive as text, and a row gets pasted one column to the right. pamoq fixes the common problems on the way in and records every change, so nothing happens behind your back.</p>}
      sections={[
        {
          id: "fixes", title: "What pamoq fixes",
          body: (
            <table>
              <thead><tr><th scope="col">Problem</th><th scope="col">Example</th><th scope="col">Becomes</th></tr></thead>
              <tbody>
                <tr><td>Values in the wrong column, or a row shifted sideways</td><td>An order number under Amount</td><td>Moved to the column it fits</td></tr>
                <tr><td>Extra spaces</td><td>“ Nairobi ”</td><td>“Nairobi”</td></tr>
                <tr><td>Placeholders for “no value”</td><td>N/A, -, null, #REF!</td><td>Empty</td></tr>
                <tr><td>Numbers written as text</td><td>“KES 1,200”, “15%”</td><td>1200, 15</td></tr>
                <tr><td>Dates written as text, even mixed formats</td><td>03/02/2025 and 2025-02-04</td><td>Real dates (day-first unless only month-first fits)</td></tr>
                <tr><td>Yes/no written many ways</td><td>yes, Y, TRUE, 1</td><td>Yes / No</td></tr>
                <tr><td>The same category spelled differently</td><td>nairobi, NAIROBI</td><td>The most common spelling</td></tr>
                <tr><td>Exact duplicate rows</td><td>The same row twice</td><td>Counted; removed only if you choose</td></tr>
              </tbody>
            </table>
          ),
        },
        {
          id: "never-changed", title: "What pamoq never changes",
          body: (
            <ul>
              <li>Phone numbers, IDs, account and reference numbers stay text, so leading zeros (0712…) are kept.</li>
              <li>A value only moves to another column when exactly one empty cell in that row fits its pattern. When in doubt, pamoq leaves it where it is.</li>
              <li>Your original file or sheet is never edited. pamoq only changes its own copy.</li>
            </ul>
          ),
        },
        {
          id: "review", title: "See every change",
          body: (
            <>
              <p>Open a dataset and choose the <Ui>What was cleaned</Ui> tab. The table shows each changed row and only the columns that changed: the original is struck through in red with −, and the stored value is in green with +.</p>
              <Shot shot={SHOTS.cleaned} />
              <p>Below it, the summary lists each fix per column. Click a fix to expand the exact rows it touched. For moved values, it shows where the new value came from and where the old one went.</p>
            </>
          ),
        },
        {
          id: "column-changes", title: "Review what pamoq changed in your columns",
          body: (
            <>
              <p>pamoq&apos;s AI may also rename columns (a blank or generic header such as “column 3” gets a name from its values), and the cleaner may read a column as dates, numbers or yes/no. All of it is listed per column at the top of the <Ui>Columns</Ui> tab:</p>
              <Shot shot={SHOTS.columnReview} />
              <ul>
                <li><Ui>Renamed from “…”</Ui>: click <Ui>Use original name</Ui> to go back to your header, or the pencil next to any column to choose your own name. Questions and the Data tab use the new name straight away; rebuild the dashboard to update chart titles.</li>
                <li><Ui>Read as dates / numbers / yes/no</Ui> and <Ui>Misplaced values put back</Ui>: click <Ui>See the cells</Ui> to open What was cleaned, filtered to that column.</li>
                <li><Ui>Left out of analysis</Ui>: pamoq&apos;s reason is shown; click <Ui>Include</Ui>, then rebuild the dashboard.</li>
              </ul>
            </>
          ),
        },
        {
          id: "undo", title: "Turn a fix off",
          body: (
            <>
              <p>For uploads, untick <Ui>Applied</Ui> on any column before creating the dashboard (see <Link href="/docs/upload#review-fixes">Upload a file</Link>). That column is then stored exactly as in your file.</p>
              <Note>Synced data (Google Sheets, links and APIs) is cleaned automatically on every sync, and each sync&apos;s changes replace the previous record. To change how a value is read, fix it at the source; the next sync picks it up.</Note>
            </>
          ),
        },
      ]}
    />
  );
}
