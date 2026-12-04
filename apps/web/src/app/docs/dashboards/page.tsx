import type { Metadata } from "next";
import Link from "next/link";
import { DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Help: dashboards and questions",
  "Read your pamoq dashboard, ask questions in plain words, see how each answer was checked, and choose which columns are analysed.");

export default function Page() {
  return (
    <DocsPage
      slug="dashboards"
      intro={<p>Every dataset gets its own page: a dashboard pamoq builds for you, a box for questions, and tabs to see the raw data, the columns and what was cleaned.</p>}
      sections={[
        {
          id: "dataset-page", title: "The dataset page",
          body: (
            <>
              <Shot shot={SHOTS.dashboard} />
              <ul>
                <li><Ui>Dashboard</Ui>: headline numbers first, then trends over time, then breakdowns. Titles and the line under each chart say exactly what is counted or totalled. Numbers are recalculated every time you open the page, so they include the latest sync.</li>
                <li><Ui>Data</Ui>: every row as pamoq stored it, 50 at a time. Columns not used in analysis are greyed.</li>
                <li><Ui>Columns</Ui>: what pamoq thinks each column holds, and which ones it analyses (below).</li>
                <li><Ui>What was cleaned</Ui>: every change pamoq made to your data. See <Link href="/docs/cleaning">What pamoq cleans</Link>.</li>
              </ul>
            </>
          ),
        },
        {
          id: "ask", title: "Ask a question",
          body: (
            <>
              <Steps>
                <li>Type a question in your own words, such as “Which branch had the highest total sales?”, or click a suggestion.</li>
                <li>Wait a few seconds while pamoq writes the query and checks it. Answers usually take 10–40 seconds.</li>
                <li>Read the one-sentence answer and its chart. Switch to <Ui>Table</Ui> to see the exact numbers.</li>
              </Steps>
              <p>Good questions name what to measure and how to group it: “total sales by month”, “how many orders per status”, “top 5 products by quantity”. If an answer isn&apos;t what you meant, rephrase it with the column name you see in the Columns tab.</p>
            </>
          ),
        },
        {
          id: "how-checked", title: "How answers are checked",
          body: (
            <>
              <p>Behind every answer is a small team of AI agents and fixed safety rules. Open <Ui>How was this calculated?</Ui> to see each step:</p>
              <Shot shot={SHOTS.answer} />
              <ul>
                <li><Ui>Writer</Ui> turns your question into a database query.</li>
                <li><Ui>Safety gates</Ui> (fixed rules, not AI) allow a single read-only query on your own tables only.</li>
                <li><Ui>Dry run</Ui> checks the query against your real tables without running it.</li>
                <li><Ui>Reviewer</Ui> checks the logic, for example that “highest sales” adds up sales per branch rather than taking the single biggest sale.</li>
                <li><Ui>Executor</Ui> runs it with read-only access, and the transaction is always rolled back, so your data can&apos;t be changed.</li>
                <li><Ui>Verifier</Ui> checks the result answers your question, and <Ui>Presenter</Ui> chooses the chart.</li>
              </ul>
              <p>If a checker finds a problem, the query goes back to the writer (shown with a circular arrow). If doubts remain after three tries, the answer shows a <Ui>Not fully verified</Ui> warning: check it before relying on it.</p>
            </>
          ),
        },
        {
          id: "ask-for-a-chart", title: "Ask for a chart",
          body: (
            <>
              <p>Describe the chart you want. pamoq answers it like any question, through the same checks, and draws it:</p>
              <table>
                <thead><tr><th scope="col">Type</th><th scope="col">What happens</th></tr></thead>
                <tbody>
                  <tr><td>“Plot sales over time”, “Graph orders per product”, “Visualise orders per status”</td><td>A chart below the question. pamoq picks the chart type.</td></tr>
                  <tr><td>“Create a pie chart of orders by status”, “Show sales by branch <Ui>as a bar chart</Ui>”</td><td>A chart of the type you named, when the result fits it</td></tr>
                  <tr><td>“<Ui>Add</Ui> a pie chart of sales by category”, “Put a chart of orders per city <Ui>on my dashboard</Ui>”, “… <Ui>and pin it</Ui>”</td><td>The chart is made and goes straight onto the dashboard</td></tr>
                </tbody>
              </table>
              <p>Every chart has <Ui>Add to dashboard</Ui> under it, and <Ui>Remove from dashboard</Ui> once it&apos;s there. <Ui>Customise</Ui> changes its type and columns before or after you add it.</p>
            </>
          ),
        },
        {
          id: "change-by-asking", title: "Change the dashboard by asking",
          body: (
            <>
              <p>Type a change into the same box. pamoq&apos;s dashboard agent works out which charts you mean, makes the change and says what it did:</p>
              <table>
                <thead><tr><th scope="col">Type</th><th scope="col">What happens</th></tr></thead>
                <tbody>
                  <tr><td>“Remove the payment method chart”, “Could you delete the orders by city chart?”</td><td>That chart is hidden (bring it back any time)</td></tr>
                  <tr><td>“Hide the over time charts”</td><td>Every chart matching those words is hidden</td></tr>
                  <tr><td>“Make sales over time a bar chart”</td><td>The chart type changes</td></tr>
                  <tr><td>“Make transactions by branch bigger”</td><td>The card gets larger (or smaller, medium)</td></tr>
                  <tr><td>“Move sales by branch to the top”</td><td>The card moves to the top (or bottom)</td></tr>
                  <tr><td>“Replace the status pie with a bar chart”</td><td>The chart type changes</td></tr>
                  <tr><td>“Rename the amount per branch chart to Branch takings”</td><td>The chart gets your title</td></tr>
                  <tr><td>“Show the payment method chart again”, “Show the hidden charts”</td><td>Hidden charts come back</td></tr>
                  <tr><td>“Add a chart of orders per product and remove the payment status charts”</td><td>Several changes at once</td></tr>
                </tbody>
              </table>
              <Shot shot={SHOTS.command} />
              <ul>
                <li>Name charts by the words in their titles, or the words you used when you asked for them (“amount” finds a chart titled “Revenue”). If pamoq can&apos;t tell which chart you mean, it says so and changes nothing.</li>
                <li><Ui>Undo</Ui> puts the dashboard back exactly as it was, including removing any chart that was added.</li>
                <li>On the Compare page, the same requests change the Combined dashboard.</li>
                <li>To arrange things by hand, use <Ui>Customise</Ui> on the dashboard. See <Link href="/docs/sql-and-layouts#layout">Your own SQL, charts and layouts</Link>.</li>
              </ul>
            </>
          ),
        },
        {
          id: "pin", title: "Add answers to the dashboard",
          body: (
            <p>Click <Ui>Add to dashboard</Ui> under an answer to put it on the dataset&apos;s dashboard. Added charts are recalculated with fresh numbers every time. Take one off with <Ui>Remove from dashboard</Ui> under the answer, or the × on its card.</p>
          ),
        },
        {
          id: "clear", title: "Clear earlier questions",
          body: (
            <ul>
              <li>Under <Ui>Earlier questions</Ui>, click the × on a question to remove it. If it was pinned, it also leaves the dashboard.</li>
              <li>Click <Ui>Clear history</Ui>, then <Ui>Clear</Ui>, to remove all earlier questions at once. Pinned answers stay on the dashboard.</li>
              <li><Ui>Clear answers</Ui> above the answers just tidies the page; the answers stay in your history.</li>
              <li>The same controls are on the Compare page for questions across datasets.</li>
            </ul>
          ),
        },
        {
          id: "columns", title: "Choose which columns are analysed",
          body: (
            <>
              <p>pamoq&apos;s AI reads every column and decides what it holds and whether it&apos;s worth analysing. Phone numbers, IDs and mostly empty columns are usually left out. You decide in the end:</p>
              <Shot shot={SHOTS.columns} />
              <Steps>
                <li>Open the <Ui>Columns</Ui> tab.</li>
                <li>Switch columns in or out, or click <Ui>Use pamoq&apos;s suggestions</Ui>.</li>
                <li>Click <Ui>Rebuild dashboard with these columns</Ui>.</li>
              </Steps>
              <Note>Columns you switch off stay saved and visible in the Data tab, but dashboards and questions ignore them.</Note>
            </>
          ),
        },
      ]}
    />
  );
}
