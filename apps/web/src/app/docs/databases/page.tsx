import type { Metadata } from "next";
import Link from "next/link";
import { Block, DocTable, DocsPage, Note, Steps, Ui } from "@/components/docs/docs-page";
import { Shot } from "@/components/docs/shot";
import { SHOTS } from "@/lib/docs";
import { pageMetadata } from "@/lib/metadata";

export const metadata: Metadata = pageMetadata("docs-databases");

export default function Page() {
  return (
    <DocsPage
      slug="databases"
      intro={<>
        <p>pamoq can read straight from your own database: <Ui>PostgreSQL</Ui> (including Amazon RDS, Google Cloud SQL, Azure, Supabase and Neon), <Ui>MySQL</Ui> and <Ui>MariaDB</Ui>, and <Ui>MongoDB</Ui> (including Atlas).</p>
        <p>pamoq only ever reads. You give it an account that can&apos;t change anything, the connection is always encrypted, and by default your rows stay in your database.</p>
      </>}
      sections={[
        {
          id: "overview", title: "In short",
          body: (
            <ol>
              <li><a href="#read-only-account">Create a read-only account</a> for pamoq in your database (copy the commands below).</li>
              <li><a href="#network">Let pamoq&apos;s server reach the database</a>, with encryption required.</li>
              <li><a href="#connect">Connect it in pamoq</a>: choose the tables, and choose whether the data stays in your database (<Ui>live</Ui>) or pamoq keeps a <a href="#replica">replica</a> in sync.</li>
            </ol>
          ),
        },
        {
          id: "read-only-account", title: "1. Create a read-only account",
          body: (
            <>
              <p>Always give pamoq its own account, never your application&apos;s or an admin login. <strong>pamoq checks the account before connecting and refuses it if it can change anything:</strong></p>
              <ul>
                <li>insert, update or delete rows;</li>
                <li>create or drop tables;</li>
                <li>act as a superuser, owner or admin.</li>
              </ul>
              <p>It checks again on every sync, so an account that gains more rights later stops being used. Use a long random password (a password manager can generate one).</p>

              <h3 id="postgres">PostgreSQL</h3>
              <p>Run this as an admin (for example in <code>psql</code> or your cloud console&apos;s query editor). Replace the highlighted values before running the commands.</p>
              <Block label="PostgreSQL · Read-only account" placeholders={["a-long-random-password", "shop", "public.orders", "public.customers"]} hint="Replace the highlighted password, database and tables">{`-- 1. A login only pamoq uses
CREATE ROLE pamoq_reader LOGIN PASSWORD 'a-long-random-password';

-- 2. Read-only by default, with limits
ALTER ROLE pamoq_reader SET default_transaction_read_only = on;
ALTER ROLE pamoq_reader SET statement_timeout = '30s';
ALTER ROLE pamoq_reader CONNECTION LIMIT 5;

-- 3. Only the tables pamoq should see
GRANT CONNECT ON DATABASE shop TO pamoq_reader;
GRANT USAGE ON SCHEMA public TO pamoq_reader;
GRANT SELECT ON public.orders, public.customers TO pamoq_reader;
-- …or every table in the schema, now and later:
-- GRANT SELECT ON ALL TABLES IN SCHEMA public TO pamoq_reader;
-- ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO pamoq_reader;

-- 4. Nobody but owners can create objects (PostgreSQL 14 and older allow it by default)
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON DATABASE shop FROM PUBLIC;`}</Block>
              <ul>
                <li><Ui>Supabase:</Ui> run it in the SQL editor. Connect to the <em>direct connection</em> host (Project settings → Database), and paste the CA certificate from the same page under <Ui>Encryption</Ui>. Don&apos;t use the <code>postgres</code> user: pamoq refuses it because it can write.</li>
                <li><Ui>Amazon RDS / Aurora:</Ui> paste the <a href="https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem" rel="noopener noreferrer" target="_blank">RDS CA bundle</a> under <Ui>Encryption</Ui>, and set <code>rds.force_ssl = 1</code> in the parameter group.</li>
                <li><Ui>Neon</Ui> and <Ui>Google Cloud SQL</Ui> with public certificates need no CA.</li>
                <li>For self-signed servers, paste the CA that signed the server&apos;s certificate.</li>
              </ul>
              <Note>To keep personal details out of pamoq entirely, create a <code>VIEW</code> without those columns (names, phone numbers, emails) in a separate schema and grant SELECT on the view only.</Note>

              <h3 id="mysql">MySQL and MariaDB</h3>
              <Block label="MySQL / MariaDB · Read-only account" placeholders={["a-long-random-password", "shop", "orders", "%"]} hint="Replace the highlighted password, database, table and allowed host">{`CREATE USER 'pamoq_reader'@'%' IDENTIFIED BY 'a-long-random-password' REQUIRE SSL;
GRANT SELECT, SHOW VIEW ON shop.* TO 'pamoq_reader'@'%';      -- or ON shop.orders
ALTER USER 'pamoq_reader'@'%' WITH MAX_USER_CONNECTIONS 5;`}</Block>
              <p>Replace <code>%</code> with pamoq&apos;s address to accept the account only from there. <code>REQUIRE SSL</code> makes the server itself refuse unencrypted logins.</p>

              <h3 id="mongodb">MongoDB</h3>
              <Block label="MongoDB shell · Read-only account" placeholders={["shop"]} hint="Replace the highlighted database name">{`use shop
db.createUser({
  user: "pamoq_reader",
  pwd: passwordPrompt(),
  roles: [{ role: "read", db: "shop" }]
})`}</Block>
              <p>In <Ui>MongoDB Atlas</Ui>: go to <Ui>Database Access</Ui> → <Ui>Add new database user</Ui>, choose password authentication, and under <Ui>Database User Privileges</Ui> add the built-in role <code>read</code> on your database only (not <code>readWrite</code> or <code>atlasAdmin</code>).</p>
              <p>pamoq needs MongoDB 5.0 or newer.</p>
            </>
          ),
        },
        {
          id: "network", title: "2. Let pamoq reach the database",
          body: (
            <>
              <ul>
                <li><Ui>Allow only pamoq&apos;s address.</Ui> In your firewall, security group or Atlas <Ui>Network Access</Ui> list, allow the public IP address of the server pamoq runs on, and nothing broader (not <code>0.0.0.0/0</code>).</li>
                <li><Ui>Require encryption on the server.</Ui> PostgreSQL: use only <code>hostssl</code> lines in <code>pg_hba.conf</code> (or <code>rds.force_ssl</code>). MySQL: <code>REQUIRE SSL</code> or <code>require_secure_transport=ON</code>. MongoDB: <code>net.tls.mode: requireTLS</code> (always on in Atlas).</li>
                <li>pamoq connects only to public addresses. Addresses inside private networks, such as <code>localhost</code>, <code>10.x</code> or <code>192.168.x</code>, are refused, so a connection can&apos;t be used to reach other systems.</li>
              </ul>
              <Note>If you <strong>host pamoq yourself</strong> on the same private network as the database, set <code>DB_ALLOW_PRIVATE_HOSTS=true</code> in pamoq&apos;s environment. pamoq&apos;s own services stay blocked either way.</Note>
            </>
          ),
        },
        {
          id: "connect", title: "3. Connect it in pamoq",
          body: (
            <>
              <Steps>
                <li>Click <Ui>Add data</Ui> → <Ui>Database</Ui> and pick <Ui>PostgreSQL</Ui>, <Ui>MySQL / MariaDB</Ui> or <Ui>MongoDB</Ui>.</li>
                <li>Fill in the host, port, database and the read-only user and password. Or paste a connection address (<code>postgres://…</code>, <code>mysql://…</code>, <code>mongodb+srv://…</code>) into <Ui>Paste a connection address</Ui>. Your browser splits it into the fields; the address itself isn&apos;t sent or stored.</li>
                <li>Under <Ui>Encryption</Ui>, paste a CA certificate if your provider needs one (see above), and a client certificate if your server requires mutual TLS.</li>
                <li>Under <Ui>Where should the data stay?</Ui> pick <Ui>In your database</Ui> (live) or <Ui>A replica in pamoq</Ui>. See <a href="#live-or-replica">the difference</a>. For a PostgreSQL replica you can also tick <Ui>Follow the change log</Ui> once it&apos;s <a href="#change-log">set up</a>.</li>
                <li>Click <Ui>Check access and choose tables</Ui>. pamoq connects, confirms the account can only read, and lists the tables (or collections) it can see. Untick any you don&apos;t want analysed.</li>
                <li>Check the schedule. Live connections check for new tables and columns every few hours. Replicas start at <Ui>every 15 minutes</Ui>; you can choose 5 or 30 minutes, or hours.</li>
                <li>Click <Ui>Connect and build dashboard</Ui>. Each table becomes a dataset with its own dashboard.</li>
              </Steps>
              <Shot shot={SHOTS.database} />
            </>
          ),
        },
        {
          id: "live-or-replica", title: "Live or replica?",
          body: (
            <>
              <DocTable>
                <thead><tr><th scope="col"></th><th scope="col">In your database (live)</th><th scope="col">A replica in pamoq</th></tr></thead>
                <tbody>
                  <tr><td>Where rows are stored</td><td>Only in your database</td><td>Also in pamoq, in your workspace&apos;s private space</td></tr>
                  <tr><td>What pamoq keeps</td><td>Table and column names, row counts, and query results for the time you choose (5 minutes to 6 hours, or not at all), encrypted</td><td>A copy of the chosen tables, kept in sync</td></tr>
                  <tr><td>How fresh</td><td>As fresh as the result time you choose</td><td>As of the last sync: every 5, 15 or 30 minutes, or hours</td></tr>
                  <tr><td>Load on your database</td><td>A few small queries whenever dashboards and questions need them</td><td>After the first copy, only what changed (see <a href="#replica">how</a>)</td></tr>
                  <tr><td>Dashboards when your database is down</td><td>Show the last kept results, then wait</td><td>Keep working from the replica</td></tr>
                  <tr><td>Compare and questions across datasets</td><td>Not available: the data isn&apos;t in pamoq</td><td>Available, like any other data</td></tr>
                  <tr><td>Size</td><td>No limit</td><td>Up to 5 million rows per table and 1 GB per workspace</td></tr>
                </tbody>
              </DocTable>
              <p>Live datasets show <Ui>live, not copied</Ui> under their name. Connections made with the earlier <Ui>Copy it into pamoq</Ui> option are now replicas: their next sync builds the replica.</p>
            </>
          ),
        },
        {
          id: "replica", title: "How replicas stay in sync",
          body: (
            <>
              <p>The first sync copies each chosen table. After that, pamoq keeps each table in sync the lightest way it allows, and the connection shows which one it uses:</p>
              <DocTable>
                <thead><tr><th scope="col">Method</th><th scope="col">Used when</th><th scope="col">What pamoq reads each sync</th></tr></thead>
                <tbody>
                  <tr><td><Ui>Change log</Ui></td><td>MongoDB replica sets (Atlas always is one). PostgreSQL when you <a href="#change-log">set it up</a>.</td><td>Only the inserts, updates and deletes since the last sync, from the database&apos;s own change feed.</td></tr>
                  <tr><td><Ui>Changed rows</Ui></td><td>The table has a primary key and a column like <code>updated_at</code>, <code>modified</code> or <code>last_modified</code>. PostgreSQL tables without one use the row version instead.</td><td>Rows changed since the last sync, plus a 10-minute overlap so changes from slow transactions aren&apos;t missed. Once an hour, the primary keys, to remove deleted rows.</td></tr>
                  <tr><td><Ui>Full re-read</Ui></td><td>The table has no primary key, or no way to tell what changed.</td><td>The whole table, at most once an hour.</td></tr>
                </tbody>
              </DocTable>
              <ul>
                <li><Ui>Faster syncs:</Ui> give tables a primary key and an indexed <code>updated_at</code> column that your app sets on every change.</li>
                <li><Ui>Never half-updated:</Ui> a full copy is built aside and swapped in at once, so dashboards never see a half-copied table.</li>
                <li><Ui>Changes are never lost:</Ui> pamoq saves its position only after the changes are stored. An interrupted sync starts again from the same place.</li>
                <li><Ui>New columns:</Ui> when a table gains or loses a column, pamoq copies it again and rebuilds its dashboard.</li>
                <li><Ui>MySQL and MariaDB</Ui> replicas use changed rows or full re-reads. Following MySQL&apos;s binary log needs a grant that exposes every database on the server, so pamoq doesn&apos;t ask for it.</li>
                <li><Ui>MongoDB:</Ui> change streams need a replica set. A single standalone server falls back to changed rows (<code>updatedAt</code>) or full re-reads.</li>
              </ul>
              <Note>Replicas use the same read-only account and encrypted connection as live mode. The copy lives in your workspace&apos;s private space, which only your workspace can read, and is deleted when you remove the connection.</Note>
            </>
          ),
        },
        {
          id: "change-log", title: "PostgreSQL: follow the change log",
          body: (
            <>
              <p>With the change log, pamoq reads only what changed, deletes included, instead of polling tables. It needs PostgreSQL 13 or newer and a few one-off settings, so it&apos;s optional.</p>
              <Steps>
                <li>Turn on logical decoding and cap how much change history the server may keep for pamoq. Then restart PostgreSQL.
                  <Block label="PostgreSQL · Logical replication settings" placeholders={["2GB"]} hint="Set the highlighted limit to fit your available disk space">{`ALTER SYSTEM SET wal_level = 'logical';
ALTER SYSTEM SET max_slot_wal_keep_size = '2GB';   -- whatever your disk can spare`}</Block>
                  <ul>
                    <li><Ui>Amazon RDS / Aurora:</Ui> set <code>rds.logical_replication = 1</code> and <code>max_slot_wal_keep_size</code> in the parameter group, then reboot.</li>
                    <li><Ui>Supabase</Ui> and <Ui>Neon:</Ui> logical replication can be turned on in the project settings.</li>
                    <li><Ui>Google Cloud SQL:</Ui> set the <code>cloudsql.logical_decoding</code> flag.</li>
                  </ul>
                </li>
                <li>Let the read-only account read the change feed, and publish the tables pamoq should follow:
                  <Block label="PostgreSQL · Publication" placeholders={["public.orders", "public.customers"]} hint="Replace the highlighted table names">{`ALTER ROLE pamoq_reader REPLICATION;
CREATE PUBLICATION pamoq FOR TABLE public.orders, public.customers;`}</Block>
                  <p>Only publish tables that have a <strong>primary key</strong>. PostgreSQL refuses <code>UPDATE</code> and <code>DELETE</code> on a published table without one, which would break your app, so pamoq checks for this and stops with the table&apos;s name.</p>
                </li>
                <li>In pamoq, pick <Ui>A replica in pamoq</Ui>, tick <Ui>Follow the change log</Ui>, and enter the publication name (<code>pamoq</code> above).</li>
              </Steps>
              <p>pamoq checks all of this when it connects and tells you what&apos;s missing. Tables that aren&apos;t in the publication are kept in sync by changed rows instead.</p>
              <h3>What the change log changes for safety</h3>
              <ul>
                <li><Ui>Still no writes.</Ui> <code>REPLICATION</code> lets the account read the change feed and manage replication slots. It can&apos;t change your data, and pamoq still checks that the account can&apos;t write. The session stays read-only.</li>
                <li><Ui>Your disk is protected.</Ui> pamoq keeps a bookmark on your server (a replication slot named <code>pamoq_…</code>). While pamoq is away, the server keeps change history for it, up to <code>max_slot_wal_keep_size</code>. pamoq won&apos;t use the change log without that cap. If the cap is reached, PostgreSQL drops the bookmark and pamoq copies the tables again on its next sync.</li>
                <li><Ui>Removing the connection removes the bookmark.</Ui> If your database can&apos;t be reached at that moment, drop it yourself:
                  <Block label="PostgreSQL · Remove inactive pamoq slots">{`SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots
WHERE slot_name LIKE 'pamoq\\_%' AND NOT active;`}</Block>
                </li>
              </ul>
            </>
          ),
        },
        {
          id: "security", title: "How your database is protected",
          body: (
            <>
              <h3>pamoq can only read</h3>
              <p>Each of these on its own would stop a write:</p>
              <ol>
                <li><Ui>The account.</Ui> pamoq refuses accounts that can write, create objects or administer, and checks again on every sync.</li>
                <li><Ui>The session.</Ui> PostgreSQL and MySQL sessions are opened read-only. Every query runs in a <code>READ ONLY</code> transaction that is always rolled back, with a 20-second time limit. MongoDB only receives read commands.</li>
                <li><Ui>The query.</Ui> Every query, whether pamoq&apos;s AI wrote it or you did, is checked before it runs:
                  <ul>
                    <li>exactly one <code>SELECT</code>, on the tables you chose;</li>
                    <li>only standard functions (<code>COUNT</code>, <code>SUM</code>, <code>date_trunc</code>…), so a function defined in your database can&apos;t be called;</li>
                    <li>MongoDB pipelines only use read stages (<code>$match</code>, <code>$group</code>, <code>$sort</code>…), never <code>$out</code>, <code>$merge</code> or server-side JavaScript.</li>
                  </ul>
                </li>
                <li><Ui>The code.</Ui> pamoq&apos;s database connector has no way to insert, update or delete: those operations don&apos;t exist in it.</li>
              </ol>

              <h3>Everything is encrypted in transit</h3>
              <ul>
                <li>Every connection uses TLS 1.2 or newer. There is no option to turn it off: if the server doesn&apos;t offer encryption, pamoq doesn&apos;t connect.</li>
                <li>pamoq checks the server&apos;s certificate against trusted authorities (or the CA you paste) and checks that it was issued for the host name you entered (PostgreSQL <code>sslmode=verify-full</code>). A server pretending to be yours is refused before the password is sent.</li>
                <li>Optional mutual TLS: with a client certificate, your server can also verify that it&apos;s talking to pamoq.</li>
                <li>pamoq looks up the host itself and refuses internal addresses before sending anything. PostgreSQL connects to exactly the address that was checked, MySQL connections are checked again once open, and for <code>mongodb+srv</code> addresses every server listed is checked.</li>
              </ul>

              <h3>Credentials are encrypted at rest</h3>
              <ul>
                <li>The password and certificates are encrypted with pamoq&apos;s vault key (Fernet: AES with an HMAC-SHA256 check) before they&apos;re stored, and decrypted only in memory for a connection.</li>
                <li>They&apos;re never shown again, never exported, and never included in logs. Not even a hint of the password is kept.</li>
                <li>Certificates are written to a private temporary file (readable only by pamoq) for the moment of connecting, then deleted.</li>
                <li>Cached live results are encrypted with the same key, deleted when they expire, and removed with the connection.</li>
              </ul>

              <h3>If the credentials ever leaked</h3>
              <p>Set the account up as above and a leaked password is of little use:</p>
              <ul>
                <li><Ui>Nothing can be changed:</Ui> the account itself can&apos;t write, whoever uses it.</li>
                <li><Ui>Only what you granted can be read:</Ui> grant the tables or views pamoq needs, not the whole database, and leave personal columns out.</li>
                <li><Ui>Only from pamoq&apos;s address:</Ui> with the firewall rule and <code>&apos;pamoq_reader&apos;@&apos;pamoq-ip&apos;</code> (MySQL) or Atlas Network Access, the password doesn&apos;t work from anywhere else.</li>
                <li><Ui>Only encrypted:</Ui> with <code>hostssl</code> / <code>REQUIRE SSL</code>, nothing can be read off the network.</li>
              </ul>
              <p>With the <a href="#change-log">change log</a>, a leaked password also lets someone create replication slots, which can make your server keep change history. The <code>max_slot_wal_keep_size</code> cap pamoq requires limits how much.</p>
              <p>To cut pamoq off at any time, run <code>ALTER ROLE pamoq_reader PASSWORD NULL;</code> (PostgreSQL), <code>DROP USER &apos;pamoq_reader&apos;@&apos;%&apos;;</code> (MySQL) or <code>db.dropUser(&quot;pamoq_reader&quot;)</code> (MongoDB). Or remove the connection in pamoq, which deletes the stored password and cached results. To rotate the password, change it in the database, then remove and re-add the connection.</p>
            </>
          ),
        },
        {
          id: "using", title: "Using live data",
          body: (
            <>
              <ul>
                <li><Ui>Dashboards and questions</Ui> work as for any data. Ask in plain words and pamoq&apos;s agents write, check and run the query on your database.</li>
                <li><Ui>Write SQL</Ui> works too. Write PostgreSQL; for MySQL and MongoDB pamoq translates it. The table browser shows the live database&apos;s tables.</li>
                <li><Ui>MongoDB:</Ui>
                  <ul>
                    <li>Nested fields become columns: <code>customer.city</code> is <code>customer_city</code>.</li>
                    <li>Lists (arrays) aren&apos;t analysed.</li>
                    <li>A query reads one collection, with filters, grouping, totals, sorting and limits. JOINs and subqueries aren&apos;t available.</li>
                  </ul>
                </li>
                <li><Ui>Not available for live data:</Ui> <Link href="/docs/compare">Compare</Link> and questions across several datasets, because joining would mean copying your data into pamoq. Choose <Ui>A replica in pamoq</Ui> if you need them.</li>
              </ul>
            </>
          ),
        },
        {
          id: "troubleshooting", title: "If something goes wrong",
          body: (
            <DocTable>
              <thead><tr><th scope="col">pamoq says</th><th scope="col">What to do</th></tr></thead>
              <tbody>
                <tr><td>“This account can change data…” / “…can do more than read…”</td><td>Create the read-only account above and use it. Check it has no other roles granted.</td></tr>
                <tr><td>“This account can create tables in public…”</td><td>Run <code>REVOKE CREATE ON SCHEMA public FROM PUBLIC;</code> (PostgreSQL 14 and older allow it by default).</td></tr>
                <tr><td>“pamoq couldn&apos;t verify …&apos;s certificate”</td><td>Your provider uses its own certificate authority: paste its CA certificate under <Ui>Encryption</Ui>.</td></tr>
                <tr><td>“The certificate doesn&apos;t belong to …”</td><td>Use the host name the certificate was issued for (the provider&apos;s host name, not an IP address).</td></tr>
                <tr><td>“The database doesn&apos;t accept encrypted connections”</td><td>Turn on TLS/SSL on the server. pamoq never connects without it.</td></tr>
                <tr><td>“Couldn&apos;t reach …”</td><td>Check the host and port, and allow pamoq&apos;s address in the firewall or Network Access list.</td></tr>
                <tr><td>“…private network that pamoq can&apos;t reach”</td><td>Use the database&apos;s public address. Self-hosting next to it? See <a href="#network">the note above</a>.</td></tr>
                <tr><td>“The change log can&apos;t be used yet: …”</td><td>Do what the message lists (see <a href="#change-log">the setup</a>), or untick <Ui>Follow the change log</Ui>. The replica then stays in sync by changed rows.</td></tr>
                <tr><td>“…has more than 5,000,000 rows…” / “…past their 1,024 MB limit”</td><td>Leave that table out of the replica and connect it live instead, or remove other replicas.</td></tr>
                <tr><td>“…can&apos;t be run on MongoDB” in an answer</td><td>pamoq rewrites the query automatically; if it still fails, ask about one collection at a time.</td></tr>
              </tbody>
            </DocTable>
          ),
        },
      ]}
    />
  );
}
