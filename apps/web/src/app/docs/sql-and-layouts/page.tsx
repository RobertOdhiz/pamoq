import type { Metadata } from "next";
import Link from "next/link";
import { Block, DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("docs-sql-and-layouts");

export default function Page() {
  return (
    <DocsPage
      slug="sql-and-layouts"
      intro={<p>If you know SQL, write your own queries next to pamoq&apos;s question box. pamoq checks them as you type, points at mistakes exactly, and suggests improvements. Whoever wrote the query, you decide how every chart and dashboard looks.</p>}
      sections={[
        {
          id: "write-sql", title: "Write your own SQL",
          body: (
            <>
              <Steps>
                <li>Open a dataset (or the Compare page) and switch from <Ui>Ask in words</Ui> to <Ui>Write SQL</Ui>. pamoq remembers your choice.</li>
                <li>Write one <code>SELECT</code> query. Click a table or column on the right to insert its name at the cursor.</li>
                <li>Pause typing: pamoq checks the query and shows <Ui>Valid</Ui>, or the problem with its line and column, underlined in the editor. Click a problem to jump to it.</li>
                <li>Click <Ui>Run</Ui>, or press <Ui>Ctrl+Enter</Ui> (<Ui>⌘+Enter</Ui> on a Mac). Give the result a name if you like.</li>
              </Steps>
              <Shot shot={SHOTS.sqlCheck} />
              <Block label="SQL · Total sales by branch" placeholders={["kenya_branch_sales", "sales_kes", "branch"]} hint="Replace the highlighted table and column names for your dataset">{`SELECT branch, SUM(sales_kes) AS total
FROM kenya_branch_sales
GROUP BY branch
ORDER BY total DESC`}</Block>
              <h3>What the check does</h3>
              <ul>
                <li><Ui>Safety rules</Ui> (red shield): one SELECT, your own tables only, no functions that could sleep, read files or reach other servers.</li>
                <li><Ui>PostgreSQL&apos;s own check</Ui> (red cross): the database plans your query with <code>EXPLAIN</code> without running it, so it finds misspelled columns, missing tables and type mistakes, with PostgreSQL&apos;s hints (“Perhaps you meant…”).</li>
                <li><Ui>Warnings</Ui> (amber): it would run, but may not be what you meant, such as joining two datasets on columns that aren&apos;t a <Link href="/docs/compare#links">confirmed link</Link>, or a query that returns raw rows without a limit.</li>
              </ul>
              <Note>Queries run with read-only access in a transaction that is always rolled back: nothing you write can change your data. Results are capped at 5,000 rows and queries are stopped after 15 seconds.</Note>
            </>
          ),
        },
        {
          id: "suggestions", title: "Suggested improvements",
          body: (
            <ul>
              <li>Click <Ui>Suggest improvements</Ui> and pamoq&apos;s AI reviews the query against your tables: totals taken with MAX instead of SUM, joins that count rows twice, empty values topping a ranking, readability.</li>
              <li>When it has a better version, open <Ui>See the suggested query</Ui> and click <Ui>Use it</Ui> to put it in the editor. It&apos;s checked again before you run it.</li>
              <li>Suggestions come from AI and can be wrong; the check above them is exact. Claims that a column doesn&apos;t exist are dropped when PostgreSQL has already accepted it.</li>
            </ul>
          ),
        },
        {
          id: "tables", title: "See your tables",
          body: (
            <ul>
              <li><Ui>Your tables</Ui> lists every dataset in the workspace with its database table name, row count, columns and their types. The dataset you&apos;re on comes first.</li>
              <li><Ui>Sample rows</Ui> shows the first few rows, so you know what the values look like.</li>
              <li>Columns you switched off for analysis are hidden here too. Tick <Ui>Hidden</Ui> to see them (they&apos;re marked with a crossed-out eye). You can still query them; hiding only keeps them out of dashboards, AI questions and views.</li>
              <li>The <Ui>Data</Ui> tab on each dataset shows every row, 50 at a time.</li>
            </ul>
          ),
        },
        {
          id: "charts", title: "Choose how any chart looks",
          body: (
            <>
              <p>On any answer or query result, click <Ui>Customise</Ui>:</p>
              <Shot shot={SHOTS.chartCustom} />
              <ul>
                <li><Ui>Chart type</Ui>: a single number, bars, a line over time, shares of a whole, or a table.</li>
                <li><Ui>Along the axis</Ui>: which column the bars or line are grouped by (or <Ui>Automatic</Ui>).</li>
                <li><Ui>Numbers shown</Ui>: when a result has several numeric columns, tick the ones to plot.</li>
              </ul>
              <p>Your choice is saved with the answer, so if you pin it the dashboard keeps it.</p>
            </>
          ),
        },
        {
          id: "layout", title: "Arrange the dashboard",
          body: (
            <>
              <p>Click <Ui>Customise</Ui> above a dashboard (on a dataset or the Combined dashboard):</p>
              <Shot shot={SHOTS.customise} />
              <ul>
                <li><Ui>Move</Ui> cards by dragging the handle, or with the up and down arrows (keyboard friendly).</li>
                <li><Ui>Size</Ui>: S, M or L.</li>
                <li><Ui>Chart</Ui>: the same controls as above, for any card, including pamoq&apos;s own.</li>
                <li><Ui>Hide</Ui> a card you don&apos;t need. Hidden cards are listed under the dashboard; click one to show it again.</li>
                <li><Ui>Reset layout</Ui> goes back to pamoq&apos;s arrangement. Changes save as you make them; click <Ui>Done</Ui> when finished.</li>
              </ul>
              <p>You can also change the dashboard by asking. See <Link href="/docs/dashboards#change-by-asking">Dashboards and questions</Link>.</p>
            </>
          ),
        },
      ]}
    />
  );
}
