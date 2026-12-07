import type { Metadata } from "next";
import { DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("docs-compare");

export default function Page() {
  return (
    <DocsPage
      slug="compare"
      intro={<p>With more than one dataset, the <Ui>Compare</Ui> page in the top bar lets you see how they connect, ask questions that span them, and put them side by side, for example two branches&apos; sheets, or orders from your shop&apos;s API against deliveries in a Google Sheet.</p>}
      sections={[
        {
          id: "links", title: "How your data connects",
          body: (
            <>
              <p>pamoq compares the actual values in your datasets, not just the column names. When two columns share values, it suggests a link and explains it.</p>
              <Shot shot={SHOTS.links} />
              <ul>
                <li><Ui>Same records</Ui>: both columns identify the same things, like order numbers. Questions may join rows on these.</li>
                <li><Ui>Same groups</Ui>: both use the same labels, like branch names. Used for comparing totals, never to join rows.</li>
                <li>Codes like <code>ADLZ1390</code> can match <code>1390</code>; the link then says it compared digits only.</li>
                <li>A warning means pamoq&apos;s AI thinks the match may be a coincidence. Check before confirming.</li>
              </ul>
              <Steps>
                <li>Read each suggestion and click <Ui>Confirm</Ui> if it&apos;s right, or <Ui>Not related</Ui> if not.</li>
                <li>Click <Ui>Look for links again</Ui> after adding data. Live database tables are checked when you request a scan.</li>
              </Steps>
              <Note>Only confirmed links let a question join two datasets row by row. A fixed safety rule enforces this, so a wrong guess can never silently multiply your numbers.</Note>
            </>
          ),
        },
        {
          id: "ask-across", title: "Ask across all your data",
          body: (
            <p>The question box at the top of the Compare page sees datasets available from the same query source, for example “Which orders have a different amount in the sheet than in the shop?”. Live database tables can be asked about together when they come from the same connection. Answers go through the same checks as single-dataset questions, and can be added to the <Ui>Combined dashboard</Ui> on the same page.</p>
          ),
        },
        {
          id: "merge", title: "Merge tables",
          body: (
            <>
              <p>Use <Ui>Merge tables</Ui> to append rows from compatible tables into one refreshable table on the Combined dashboard. pamoq suggests related tables and columns, but you review each mapping.</p>
              <Steps>
                <li>Select two or more tables from the same source and choose <Ui>Suggest a merge</Ui>.</li>
                <li>Review the suggested output columns. Choose which source column fills each output field; fields left blank become empty for that table.</li>
                <li>For country codes and names, select the code-to-name option and enter an explicit mapping. Values without a mapping remain unchanged.</li>
                <li>Preview the merged rows and check the warnings before adding the table to your dashboard.</li>
              </Steps>
              <Note>Merge uses UNION ALL: it appends rows and preserves duplicates. It reads live tables in place and does not copy their rows into pamoq.</Note>
            </>
          ),
        },
        {
          id: "side-by-side", title: "Compare side by side",
          body: (
            <>
              <Steps>
                <li>Under <Ui>Compare side by side</Ui>, choose <Ui>By month</Ui>, <Ui>By a shared column</Ui> or <Ui>Totals only</Ui>.</li>
                <li>For each dataset, pick what to measure (a total, an average or the number of rows) and its date or grouping column. Add up to six datasets.</li>
                <li>Click <Ui>Compare</Ui>, then <Ui>Pin to dashboard</Ui> to keep it.</li>
              </Steps>
              <Shot shot={SHOTS.compare} />
              <ul>
                <li>Each dataset is totalled on its own and the totals are placed together. No rows are joined, so nothing is double counted.</li>
                <li>Measures of different kinds (sales vs units, or KES vs USD) are never drawn on one scale. Each dataset is shown as its share of its own total, so you compare the shape, not the height.</li>
              </ul>
            </>
          ),
        },
      ]}
    />
  );
}
