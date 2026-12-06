import type { Metadata } from "next";
import Link from "next/link";
import { DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("docs-upload");

export default function Page() {
  return (
    <DocsPage
      slug="upload"
      intro={<p>The quickest way to start: drop in a spreadsheet, check what pamoq tidied, and create your dashboard. Nothing is saved until you click <Ui>Create dashboard</Ui>.</p>}
      sections={[
        {
          id: "what-files", title: "Which files work",
          body: (
            <ul>
              <li>CSV, TSV or text files (<code>.csv</code>, <code>.tsv</code>, <code>.txt</code>) and Excel (<code>.xlsx</code>, <code>.xls</code>), up to 50 MB.</li>
              <li>The column names should sit in one row above the data. Blank or generic headers are fine; pamoq names them from their values.</li>
              <li>Title rows above the table, like the account details at the top of a bank or M-Pesa statement, are skipped: pamoq finds where the table starts.</li>
              <li>For Excel files with several sheets, pamoq reads the first one. Save the sheet you want first, or export it as CSV.</li>
            </ul>
          ),
        },
        {
          id: "upload", title: "Upload",
          body: (
            <>
              <Steps>
                <li>Click <Ui>Add data</Ui> at the top of any page.</li>
                <li>Choose <Ui>Upload a file</Ui>, then drop your file in the box or click it to pick one.</li>
              </Steps>
              <Shot shot={SHOTS.addData} />
            </>
          ),
        },
        {
          id: "check-columns", title: "Check your columns",
          body: (
            <>
              <p>pamoq shows a preview with a set of controls above every column. It also guesses what each column holds (a date, an amount, a category, an ID…) and switches off columns that rarely help analysis, such as phone numbers or free-text notes.</p>
              <Shot shot={SHOTS.uploadReview} />
              <ul>
                <li><Ui>Keep</Ui> (the box next to the name): untick to leave a column out entirely.</li>
                <li><Ui>Use in analysis</Ui>: kept but unticked columns are still saved, and you can see them in the Data tab, but dashboards and questions ignore them. You can change this later in the Columns tab.</li>
                <li><Ui>Type</Ui>: change it if pamoq read a column wrongly, for example a code that looks like a number.</li>
              </ul>
            </>
          ),
        },
        {
          id: "review-fixes", title: "Review what pamoq tidied",
          body: (
            <>
              <p>The review starts with a summary. Choose <Ui>Review cleaning and duplicates</Ui> for the individual fixes, or <Ui>Preview rows and edit columns</Ui> to see the data and adjust columns.</p>
              <p>If anything needed fixing (stray spaces, “N/A”, amounts written as “KES 1,200”, mixed date formats, values in the wrong column), pamoq lists every fix per column. Untick <Ui>Applied</Ui> to keep that column exactly as it was in your file.</p>
              <Shot shot={SHOTS.uploadFixes} />
              <p>Switch the preview to <Ui>Rows with changes</Ui> to see each changed cell, with your original value struck through underneath.</p>
              <Shot shot={SHOTS.uploadDiff} />
              <p>The full list of fixes is in <Link href="/docs/cleaning">What pamoq cleans</Link>.</p>
            </>
          ),
        },
        {
          id: "create", title: "Create the dashboard",
          body: (
            <>
              <p>Click <Ui>Create dashboard</Ui>. pamoq saves the data, reads each column with its AI, and builds a starter dashboard, usually within a minute. Then head to <Link href="/docs/dashboards">Dashboards and questions</Link>.</p>
              <Note>An uploaded file doesn&apos;t refresh by itself. To keep data current automatically, connect it from <Link href="/docs/google-sheets">Google Sheets</Link> or a <Link href="/docs/apis">link or API</Link> instead.</Note>
            </>
          ),
        },
      ]}
    />
  );
}
