import type { Metadata } from "next";
import Link from "next/link";
import { Block, DocTable, DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("docs-apis");

export default function Page() {
  return (
    <DocsPage
      slug="apis"
      intro={<p>If your data lives in another tool (a shop, a booking system, your own app), pamoq can pull it straight from its API and keep it in sync. Use <Ui>JSON or CSV link</Ui> for a single address, or <Ui>API with routes</Ui> for several endpoints that share one address. Both have the same <Ui>Request</Ui> settings as tools like Postman: authorization, headers and query parameters.</p>}
      sections={[
        {
          id: "before-you-start", title: "Before you start: what you need",
          body: (
            <ul>
              <li><Ui>The address</Ui> of the data, from the tool&apos;s API documentation (often under “API”, “Developers” or “Integrations”).</li>
              <li><Ui>How the API checks who you are</Ui> (its authentication), and a key or token for pamoq. See <a href="#which-key">which key to create</a>.</li>
              <li>Any <Ui>headers or parameters</Ui> the documentation says every request needs. If you already call the API from Postman, copy the same settings.</li>
              <li>The address must be reachable on the public internet. For your protection pamoq refuses addresses inside private networks (such as <code>localhost</code> or <code>192.168…</code>).</li>
            </ul>
          ),
        },
        {
          id: "json-or-csv-link", title: "JSON or CSV link (one address)",
          body: (
            <>
              <Steps>
                <li>Click <Ui>Add data</Ui> → <Ui>JSON or CSV link</Ui>.</li>
                <li>Paste the full address, for example <code>https://api.yourshop.example/v1/orders</code> or a link to a <code>.csv</code> export.</li>
                <li>Fill in the <a href="#request-settings">Request settings</a> the API needs (often just the authorization).</li>
                <li>Click <Ui>Test first</Ui>. pamoq makes the request and says what it found, without saving anything. Then click <Ui>Connect and build dashboard</Ui>.</li>
              </Steps>
              <Shot shot={SHOTS.jsonLink} />
            </>
          ),
        },
        {
          id: "api-with-routes", title: "API with routes (several endpoints)",
          body: (
            <>
              <p>Use this when an API has several kinds of records under one address, such as orders, customers and products. Each route becomes its own dataset, synced together with the same request settings.</p>
              <Steps>
                <li>Click <Ui>Add data</Ui> → <Ui>API with routes</Ui>.</li>
                <li><Ui>Base address</Ui>: the part every endpoint shares, without a trailing slash, e.g. <code>https://api.yourshop.example/v1</code>.</li>
                <li><Ui>Routes</Ui>: one per line, each starting with <code>/</code>. pamoq joins each to the base address, so <code>/orders</code> is fetched from <code>https://api.yourshop.example/v1/orders</code>.</li>
                <li>Fill in the <a href="#request-settings">Request settings</a>, click <Ui>Test first</Ui>, then <Ui>Connect and build dashboard</Ui>.</li>
              </Steps>
              <Shot shot={SHOTS.apiRoutes} />
              <h3>Routes that depend on another route</h3>
              <p>Some data is only available per record, such as each order&apos;s items at <code>/orders/123/items</code>. Write the route with the record&apos;s field in braces, and list the parent route as well:</p>
              <Block label="API routes · One path per line" placeholders={["orders", "customers", "id", "items"]} hint="Replace highlighted names and keep the slashes and braces">{"/orders\n/customers\n/orders/{id}/items"}</Block>
              <ul>
                <li>pamoq fetches <code>/orders</code>, then <code>/orders/&lt;id&gt;/items</code> for each order, using the order&apos;s <code>id</code> field. The name in braces must be a field of the parent&apos;s records (<code>{"{id}"}</code>, <code>{"{order_id}"}</code>…).</li>
                <li>Each item gets a column such as <code>orders_id</code>, so pamoq can <Link href="/docs/compare#links">link</Link> items back to their orders.</li>
                <li>Only one placeholder per route, and the parent route must be in the list.</li>
              </ul>
              <h3>Rules for routes</h3>
              <ul>
                <li>Up to 20 routes per connection. Each must return JSON.</li>
                <li>Write paths only. Put filters such as <code>status=paid</code> in <Ui>Query params</Ui> instead: they&apos;re sent with every route.</li>
                <li>Routes with a placeholder are fetched for up to 200 parent records per sync.</li>
              </ul>
            </>
          ),
        },
        {
          id: "request-settings", title: "Request settings (like Postman)",
          body: (
            <>
              <p>Every API connection has a <Ui>Request</Ui> box. Fill in the tabs the API needs; a dot or a number on a tab shows it&apos;s in use.</p>
              <Shot shot={SHOTS.requestAuth} />
              <h3>Always GET</h3>
              <p>pamoq fetches data to analyse it, nothing else, so every request is a <Ui>GET</Ui>. It never sends POST, PUT, PATCH, DELETE or any other method, even to an API that would accept them, so it can&apos;t create, change or delete anything in your other tools. This is enforced on every request to your tools, not just in this form.</p>
              <Note>If an API only returns your data in answer to a POST (some reporting endpoints do), look in its documentation for a GET alternative, such as an export or list endpoint with filters as query parameters, or a scheduled CSV export you can link to.</Note>
              <h3>Authorization</h3>
              <DocTable>
                <thead><tr><th scope="col">Type</th><th scope="col">What pamoq sends</th><th scope="col">Use when the docs say…</th></tr></thead>
                <tbody>
                  <tr><td>No auth</td><td>Nothing</td><td>The data is public</td></tr>
                  <tr><td>Bearer token</td><td><code>Authorization: Bearer &lt;token&gt;</code></td><td>“Bearer token”, “access token”, “personal access token”, or an OAuth token you already have</td></tr>
                  <tr><td>API key, in a header</td><td><code>&lt;name&gt;: &lt;key&gt;</code>, e.g. <code>X-API-Key: …</code></td><td>“Send your key in the X-API-Key header” (use the exact header name from the docs)</td></tr>
                  <tr><td>API key, in query params</td><td><code>?&lt;name&gt;=&lt;key&gt;</code> added to the address</td><td>“Add <code>api_key=…</code> to the URL”</td></tr>
                  <tr><td>Basic auth</td><td>Your username and password, encoded as the standard <code>Authorization: Basic …</code> header</td><td>“Basic authentication”, or a key used as the username with an empty or fixed password</td></tr>
                </tbody>
              </DocTable>
              <h3>Headers and query params</h3>
              <p>Add any extra header (such as <code>Accept: application/json</code> or an account ID) or parameter (such as <code>status=paid</code> or <code>limit=100</code>) the API needs. They&apos;re sent with every request, and for API with routes, with every route.</p>
              <Shot shot={SHOTS.requestParams} />
              <ul>
                <li>Tick <Ui>Secret</Ui> for any value that grants access. Names that clearly hold a secret (anything with <code>key</code>, <code>token</code>, <code>secret</code>, <code>auth</code>, <code>cookie</code> or <code>password</code>) are always treated as secret.</li>
                <li>pamoq sets <code>Host</code>, <code>Content-Length</code> and similar headers itself; those can&apos;t be overridden.</li>
              </ul>
              <h3>Preview the request</h3>
              <p>Open <Ui>Preview the request</Ui> to see exactly what pamoq will send: the full address with parameters and every header. Secrets show as <code>••••</code>.</p>
              <Note>Keys, tokens, passwords and secret values are stored encrypted, used only to fetch your data, and never shown again, not even to you. To change one, add the connection again with the new value and remove the old one.</Note>
            </>
          ),
        },
        {
          id: "which-key", title: "Which key to create",
          body: (
            <>
              <p>In your tool&apos;s settings (often <Ui>Settings → API</Ui>, <Ui>Developers</Ui> or <Ui>Integrations</Ui>), create a new key or token just for pamoq:</p>
              <ul>
                <li><Ui>Read-only.</Ui> pamoq only ever reads. If the tool offers scopes or permissions, give read access to just the data you&apos;re connecting (for example “orders: read”). Never use an admin or “full access” key.</li>
                <li><Ui>A key for pamoq alone.</Ui> Name it “pamoq” so you can recognise it, and revoke it in your tool to cut access instantly.</li>
                <li><Ui>No expiry, or a long one.</Ui> When a key expires, syncs stop until you connect again with a new one.</li>
              </ul>
              <Note tone="warn">OAuth sign-in flows (“Connect with…” buttons that open the other tool) aren&apos;t supported yet. If your tool gives you a long-lived access token, use it as a Bearer token.</Note>
            </>
          ),
        },
        {
          id: "what-json-works", title: "What the data should look like",
          body: (
            <>
              <p>pamoq understands the usual shapes: a list of records, or an object with the list inside it.</p>
              <Block label="JSON response shapes · List and paged object">{`[ { "id": 1, "total": 1200, "branch": "Nairobi" }, … ]

{ "orders": [ { "id": 1, … }, … ], "total": 208, "skip": 0, "limit": 30 }`}</Block>
              <ul>
                <li><Ui>Paging</Ui> is followed automatically for the common styles (next-page links, cursors, page numbers, and total/skip/limit), up to 200 pages per route.</li>
                <li><Ui>Nested objects</Ui> become columns, such as <code>meta__created_at</code>. Lists nested inside a record are skipped; expose them as their own route instead (see routes that depend on another route).</li>
                <li>A CSV link gets the same <Link href="/docs/cleaning">cleaning</Link> as an uploaded file.</li>
              </ul>
            </>
          ),
        },
        {
          id: "incremental", title: "Only new and changed records",
          body: (
            <>
              <p>By default each sync reads every page of every route again. For large APIs, tick <Ui>Only fetch new and changed records</Ui> and fill in three names from the API&apos;s documentation:</p>
              <DocTable>
                <thead><tr><th scope="col">Field</th><th scope="col">What it is</th><th scope="col">Example</th></tr></thead>
                <tbody>
                  <tr><td><Ui>Changed-at field</Ui></td><td>A field that gets newer whenever a record changes. Nested fields use dots.</td><td><code>updated_at</code>, <code>meta.modified</code></td></tr>
                  <tr><td><Ui>ID field</Ui></td><td>The field that identifies a record, so a changed record replaces its old copy.</td><td><code>id</code></td></tr>
                  <tr><td><Ui>“Changed since” parameter</Ui></td><td>The query parameter the API offers for “only records changed after…”. Optional.</td><td><code>updated_since</code>, <code>modified_after</code>, <code>since</code></td></tr>
                </tbody>
              </DocTable>
              <ul>
                <li>After each sync pamoq remembers the newest changed-at value and sends it as the parameter next time, for example <code>?updated_since=2026-03-01T09:00:00Z</code>. Times are sent in ISO 8601, in UTC.</li>
                <li>Without a parameter, pamoq still reads every page but only saves what changed: nothing is duplicated.</li>
                <li><Ui>Deleted records:</Ui> APIs rarely report them, so once a week pamoq reloads everything and records that are gone disappear.</li>
                <li>It applies to every route without <code>{"{id}"}</code>. Routes that depend on another route are reloaded in full.</li>
              </ul>
              <Note>Google Sheets and CSV links have no “changed since”. Instead pamoq compares the content with the last sync and skips the work when nothing changed: the connection says “unchanged since the last sync”.</Note>
            </>
          ),
        },
        {
          id: "troubleshooting", title: "If something goes wrong",
          body: (
            <DocTable>
              <thead><tr><th scope="col">pamoq says</th><th scope="col">What to do</th></tr></thead>
              <tbody>
                <tr><td>“… rejected the key (401)” or “(403)”</td><td>Check the auth type and the exact header or parameter name in the API docs, then that the key is correct, unexpired and has read access to that data.</td></tr>
                <tr><td>“… doesn&apos;t exist (404)”</td><td>Check the base address and route against the API documentation, including any version such as <code>/v1</code>.</td></tr>
                <tr><td>“… didn&apos;t return JSON”</td><td>The route returns a web page or another format. Check it&apos;s an API endpoint, and add <code>Accept: application/json</code> under Headers if the docs mention it.</td></tr>
                <tr><td>“pamoq only sends GET requests”</td><td>pamoq never sends other methods. Use the API&apos;s GET endpoint for the same data, with filters as query parameters.</td></tr>
                <tr><td>“needs its parent route … in the list too”</td><td>Add the route before the placeholder (e.g. <code>/orders</code> for <code>/orders/{"{id}"}/items</code>).</td></tr>
                <tr><td>“points to a private or internal network”</td><td>pamoq only connects to public internet addresses.</td></tr>
              </tbody>
            </DocTable>
          ),
        },
      ]}
    />
  );
}
