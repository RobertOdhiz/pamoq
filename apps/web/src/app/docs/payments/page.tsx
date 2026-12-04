import type { Metadata } from "next";
import Link from "next/link";
import { Block, DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("Help: payments and M-Pesa",
  "Bring Paystack and Flutterwave payments into pamoq with a secret key, read-only, and analyse M-Pesa statements.");

export default function Page() {
  return (
    <DocsPage
      slug="payments"
      intro={<>
        <p>See your sales the way your payment platform records them: <Ui>Paystack</Ui> and <Ui>Flutterwave</Ui> connect directly. <Ui>M-Pesa</Ui> statements are uploaded.</p>
        <p>pamoq only reads. It never starts a payment, refund or payout.</p>
      </>}
      sections={[
        {
          id: "paystack", title: "Paystack",
          body: (
            <>
              <Steps>
                <li>In the Paystack dashboard, open <Ui>Settings → API Keys &amp; Webhooks</Ui> and copy the <strong>secret key</strong> (<code>sk_live_…</code>). Use <code>sk_test_…</code> to try pamoq with test data first.</li>
                <li>In pamoq, click <Ui>Add data</Ui> → <Ui>Paystack</Ui> and paste the key.</li>
                <li>Tick what to bring in: <Ui>Transactions</Ui>, <Ui>Customers</Ui> and <Ui>Refunds</Ui> are ticked by default. Settlements, transfers (payouts), disputes and subscriptions are also available.</li>
                <li>Click <Ui>Connect and build dashboard</Ui>. Each choice becomes a dataset with its own dashboard.</li>
              </Steps>
              <ul>
                <li><Ui>Amounts are in the currency itself.</Ui> Paystack sends kobo, pesewas and cents; pamoq divides by 100, so 150000 becomes 1,500.00. The <code>currency</code> column says which currency.</li>
                <li>Nested details become columns, such as <code>customer__email</code> and <code>authorization__channel</code> (card, bank or mobile money).</li>
              </ul>
            </>
          ),
        },
        {
          id: "flutterwave", title: "Flutterwave",
          body: (
            <>
              <Steps>
                <li>In the Flutterwave dashboard, open <Ui>Settings → API Keys</Ui> and copy the <strong>secret key</strong> (<code>FLWSECK-…</code>, or <code>FLWSECK_TEST-…</code> for test mode).</li>
                <li>In pamoq, click <Ui>Add data</Ui> → <Ui>Flutterwave</Ui>, paste the key and tick what to bring in: <Ui>Transactions</Ui> and <Ui>Refunds</Ui> by default, plus transfers, settlements and subscriptions.</li>
                <li>Click <Ui>Connect and build dashboard</Ui>.</li>
              </Steps>
              <p>Flutterwave sends amounts in the currency itself, so they&apos;re kept as they are.</p>
            </>
          ),
        },
        {
          id: "syncing", title: "How payments stay up to date",
          body: (
            <ul>
              <li>The first sync reads everything. After that, pamoq asks only for records created since its last sync, plus the two days before. The overlap catches payments that succeed, fail or are reversed some time after they were made.</li>
              <li>Records are matched by their id, so a payment that changes status is updated, never duplicated.</li>
              <li>Once a week everything is read again in full.</li>
              <li>Choose how often in the schedule. Every few hours suits most shops.</li>
            </ul>
          ),
        },
        {
          id: "mpesa", title: "M-Pesa statements",
          body: (
            <>
              <p>Safaricom&apos;s M-Pesa API (Daraja) can only notify an app about new payments as they happen; it can&apos;t list past transactions. So M-Pesa comes in as a statement:</p>
              <Steps>
                <li>Sign in to the <Ui>M-PESA Org Portal</Ui> for your till or paybill, open <Ui>Org Statement</Ui>, choose the period, and export it as <Ui>Excel</Ui> or <Ui>CSV</Ui>.</li>
                <li>In pamoq, click <Ui>Add data</Ui> → <Ui>Upload a file</Ui> and drop the statement in.</li>
              </Steps>
              <ul>
                <li>pamoq skips the organisation details at the top of the statement and finds the table itself.</li>
                <li><code>Paid In</code>, <code>Withdrawn</code> and <code>Balance</code> become numbers, and <code>Completion Time</code> becomes a date and time. Ask things like “money paid in per day” or “top payers by Other Party Info”.</li>
                <li>Personal M-Pesa statements from the app are password-protected PDFs. Convert them to Excel first.</li>
              </ul>
              <Note>To keep M-Pesa up to date without uploading every month, paste each statement into a Google Sheet and <Link href="/docs/google-sheets">connect the sheet</Link>.</Note>
            </>
          ),
        },
        {
          id: "security", title: "How the key is protected",
          body: (
            <>
              <p>Paystack and Flutterwave don&apos;t offer read-only keys: the secret key that lists payments could also send refunds or payouts. pamoq makes sure it&apos;s only ever used to read:</p>
              <ul>
                <li><Ui>GET requests only.</Ui> pamoq&apos;s connectors have no way to send anything else, and its network guard refuses any other method on every request.</li>
                <li><Ui>Only to the platform.</Ui> The address is fixed (<code>api.paystack.co</code>, <code>api.flutterwave.com</code>), so the key can&apos;t be sent anywhere else.</li>
                <li><Ui>Encrypted at rest.</Ui> The key is encrypted before it&apos;s stored and never shown again. pamoq shows only its first and last few characters, so you can tell keys apart.</li>
              </ul>
              <p>To cut pamoq off, roll the secret key in the platform&apos;s dashboard, or remove the connection in pamoq, which deletes the stored key. After rolling a key, add a new connection with the new one.</p>
              <Block>{`Paystack:     Settings → API Keys & Webhooks → Generate new secret key
Flutterwave:  Settings → API Keys → Generate secret key`}</Block>
              <Note>Rather not share a key? Both dashboards export transactions as CSV: <Link href="/docs/upload">upload the export</Link> instead.</Note>
            </>
          ),
        },
        {
          id: "troubleshooting", title: "If something goes wrong",
          body: (
            <table>
              <thead><tr><th scope="col">pamoq says</th><th scope="col">What to do</th></tr></thead>
              <tbody>
                <tr><td>“That&apos;s the public key”</td><td>Copy the secret key instead (<code>sk_…</code> or <code>FLWSECK-…</code>).</td></tr>
                <tr><td>“…didn&apos;t accept that secret key” / “refused the secret key”</td><td>The key was rolled or mistyped: copy it again from the dashboard.</td></tr>
                <tr><td>An uploaded statement shows only one column</td><td>The export may be a PDF or an image. Export the statement as Excel or CSV.</td></tr>
              </tbody>
            </table>
          ),
        },
      ]}
    />
  );
}
