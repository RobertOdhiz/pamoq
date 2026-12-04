# pamoq — Build Plan

pamoq is a self-hosted data analysis platform. Users connect their tools (API keys / OAuth) or upload files,
and get dashboards and plain-language answers without needing to know SQL.
pamoq draws its own dashboards and charts on PostgreSQL; there is no separate analytics engine (Metabase
was removed on 2026-11-18, see the decisions below).

## Principles

1. **Start simple, then improve.** Every phase ends with something that works end to end.
2. **Non-technical first.** The default path is: upload → see a dashboard → ask a question. No setup screens.
3. **Customers are separated at the database level**, not just in app code.
4. **The AI model is a config setting.** Ollama locally, OpenRouter in prod, same code.
5. **Small footprint.** The whole stack (Postgres, api, web) runs on a 2 GB server.

## Architecture

```
Browser ── web (Next.js) ──► api (FastAPI) ──┬─► Postgres: pamoq_app       (users, tenants, encrypted credentials)
                                             ├─► Postgres: pamoq_warehouse (one schema + read-only role per tenant)
                                             ├─► customers' own databases  (read-only, verified TLS: live or replica)
                                             └─► LLM (OpenAI-compatible): Ollama local → OpenRouter prod
```

| Piece | Choice | Why |
|---|---|---|
| Dashboards and charts | pamoq's own (SQL cards, hand-drawn SVG charts) | No embed badges or third-party cookies, and no extra service to run |
| Backend | Python 3.12, FastAPI, managed with `uv` | Same language as PydanticAI and dlt |
| AI agents | PydanticAI over an OpenAI-compatible endpoint | Ollama and OpenRouter both expose `/v1` with the same format; swapping models changes only env vars |
| Local models | Ollama on the host (not in Docker, so it can use the Metal GPU). `qwen2.5-coder:7b` for SQL | 16 GB M4 runs 7B models comfortably |
| SQL safety | `sqlglot` parse + allowlist (SELECT only), read-only tenant role, statement timeout, row limit | AI-written SQL is never trusted |
| Connectors | `dlt` (data load tool), plus pamoq's own database connector and replicas | REST API loading with paging, typing and nested data handled |
| File uploads | `polars` for CSV/Excel with type detection and preview | Fast, good type inference |
| Frontend | Next.js + Tailwind | Polished UI quickly |
| Secrets | Envelope encryption (`cryptography`), master key from env now, secrets manager in prod | API keys are never returned to the browser |
| Local stack | Docker Compose: postgres, api (web on the host) | One command: `make dev` |

### How customers stay separate

For each tenant, pamoq creates schema `t_<id>` in `pamoq_warehouse`, a loader role that owns it (data is
loaded as that role) and a read-only role (queries run as that role). Roles can't see other schemas, and
can't connect to `pamoq_app`.

## Repo layout

```
docker-compose.yml   .env.example
apps/api/            FastAPI service (pamoq/ package, tests/)
apps/web/            Next.js app
infra/postgres/      init SQL (databases, base roles)
docs/                PLAN.md, decisions
```

## Status (2026-11-14)

- [x] **Phase 0** – Compose stack, automatic Metabase setup, health checks, status page (`/status`)
- [x] **Phase 1** – Sign-up/login, per-tenant schema + roles + Metabase connection, CSV/Excel upload with
  type preview, starter dashboard embedded in pamoq. Verified end to end; tenant isolation verified in Postgres.
- [x] **Phase 2** – Ask questions: PydanticAI agent on local Ollama (`qwen2.5-coder:7b`), SQL guard,
  read-only execution, plain-language answer, pamoq-drawn charts, answer history, pin to dashboard.
  Eval: **12/12 correct, ~4.3 s/question** on the sales sample (`make eval`).
- [x] **Phase 3** – Connections: Google Sheets (service account or public link), any JSON/CSV URL
  (dlt REST client, auto + offset paging). Encrypted keys, test-before-save, scheduled + manual syncs, each
  synced table becomes a dataset with a starter dashboard and AI questions. SSRF guard on user URLs.
- [x] **Sync control** – workspace time zone + per-connection schedules (every N hours, set times on chosen
  days, or manual) on a Settings page; a self-scaling sync queue (workers grow with the backlog, 2 per
  workspace max, clicks jump the line, 15-min timeout); automatic retries on network drops.
- [x] **Google service accounts, UI structure, brand** – private Sheets via a service account (pamoq's own
  via `GOOGLE_SERVICE_ACCOUNT`, or the workspace's own in Settings, keys encrypted); breadcrumbs instead of
  back links, actions where they're needed (sync/schedule on datasets and connections); favicon/PNG icons
  generated from `src/app/icon.svg` (`npm run icons`), manifest, robots, sitemap, per-page titles and
  Open Graph/Twitter images; production `next build` verified. Stripe removed.
- [x] **Landing, legal, onboarding, security** – new landing page (motion animations, product illustration,
  FAQ), Privacy/Terms/Cookie pages (drafts with [placeholders]; need legal review), cookie notice + settings,
  security headers (CSP, frame-ancestors none, HSTS in prod), 3-step sign-up (name+email → password with
  live server-side checks → workspace, country, terms checkbox), consent records (terms/privacy version and
  time), country-guessing from time zone, workspace time zone set at sign-up, sample data for first-timers,
  rate limits + account lockout + cross-site request blocking, account export/deletion (Settings → Privacy
  & data), per-dataset CSV download.
- [x] **Cleaning, navigation, keyboard, design pass** – upload cleaning with a reviewable diff (spaces,
  placeholders, currency text → numbers, day-first dates, yes/no, spelling; per-column undo, rename, retype,
  drop; optional duplicate removal; connector files cleaned automatically); phone numbers/codes keep leading
  zeros; one "Add data" page (≤3 clicks to a dashboard from anywhere) + header button + ⌘K palette; skip
  link, focus styles, keyboard charts; landing shows the real product with real sample figures; design
  system primitives (Card, Badge, Skeleton, Feedback), badges only for non-normal states, skeleton loading.
- [x] **AI agents & column control** – data steward (planner.py: profiles every column, AI decides roles/
  relevance/names, pamoq resolves and fact-checks it, adds coverage for important columns, rules fallback);
  question pipeline (agents.py: writer → safety gates → EXPLAIN dry run → AI reviewer → read-only executor
  with forced rollback → verifier → presenter), NULLS LAST enforced, unverified answers shown with a warning;
  per-value mixed date parsing; Sheets read as displayed values; phone/ID columns never numeric; dataset page
  tabs: Dashboard, Data (paged rows), Columns (AI reading + "use in analysis" + rebuild), What was cleaned;
  cleaning record stored for uploads and syncs. Eval 12/12, ~22 s/question on qwen2.5-coder:7b.
- [ ] **Phase 4** – Production readiness (next). A larger hosted model (OpenRouter) would cut the ~20-60 s
  multi-agent latency and improve column reading. Before launch: legal review of the policies and real company
  details (NEXT_PUBLIC_COMPANY_*, NEXT_PUBLIC_PRIVACY_EMAIL, NEXT_PUBLIC_DATA_REGION, DATA_REGION),
  COOKIE_SECURE=true behind HTTPS, password reset (needs email), MFA (NIST recommends 15+ char passwords
  without it), nonce-based CSP if inline scripts can be dropped.

### Decisions made during the build
- **Multi-tab Google Sheets** (`sheet_tabs.py`, service-account access only: Google lists tabs only
  through the API). Each tab is scored from its first 500 rows: header found (title rows skipped),
  >=2 columns, >=3 rows, >=20% filled, not prose in <=3 columns, not a small helper tab. Modes: `auto`
  (relevant tabs, re-checked every sync), `pick`, `link` (old behaviour; existing connections). Tabs
  with identical columns can be combined into one dataset with a "Sheet tab" column (matched by name).
  Syncs now load data only; new datasets build their dashboards in the background (2 at a time) so
  many tabs/routes finish within the 15-minute sync limit.
- **Public help at /docs (2026-11-15).** Nine pages with real screenshots (test account, invented data;
  real service-account emails swapped for placeholders before capture). Highlights are numbered boxes
  drawn over the image from measured element positions (`lib/docs.ts`), explained in a list below each
  shot. Linked from the header, footer, sitemap, account menu and ⌘K.
- **GET only, enforced twice.** pamoq is a fetch-and-analyse tool: request settings accept only GET (no
  method choice, no body), and the network guard (`netguard.check_method`) refuses any other method on
  every request to a user-supplied address, httpx and requests alike, whatever the API allows. Stored
  older settings are sent as GET. (Google's own token exchange still POSTs to Google; it isn't a user API.)
- **One router for the ask box** (`commands.route`, 2026-11-16): strips polite openings ("can you…"),
  then decides: an edit to existing charts (remove/hide/move/resize/replace/rename/show hidden) → the
  dashboard planner; "add/put/pin a … chart of X" → a checked answer to X, added to the dashboard;
  "plot/graph/create/draw a chart of X" → a checked answer drawn as a chart, with Add to dashboard;
  everything else is a question. Mixed requests are split into clauses. Card matching uses synonyms
  and the question a pinned chart was asked with; ties go to the most recent card. Rename is stored in
  the layout (`title`). Titles/summaries in another script, and "$" nobody asked for, are replaced.
- **Databases, read-only** (`dbconnect.py`, `mongosql.py`, `sources.py`; migration 014): PostgreSQL,
  MySQL/MariaDB, MongoDB. Live by default: rows stay in the person's database; a live dataset's
  table_name is a handle that `LiveSource` maps to the real table/columns, translating pamoq's
  PostgreSQL for MySQL (sqlglot + own date_trunc/decimal/GROUP BY fixes) and MongoDB (own SQL →
  read-only aggregation translator). Results cached encrypted (`live_cache`, 0–360 min). Copy mode
  loads tables like a sheet. Read-only in four layers: account check (refuse writers, owners,
  CREATE; re-checked every sync), read-only sessions + always-rolled-back READ ONLY transactions,
  query rules (one SELECT, built-in functions only, Mongo read stages only), no write path in code.
  TLS always, verified (verify-full / check_hostname), optional CA and client cert (mTLS); host
  resolved and checked (pamoq's own services, loopback, link-local always refused; private networks
  only with DB_ALLOW_PRIVATE_HOSTS). Live data is excluded from Compare/links/across questions.
  Tested against TLS-only Postgres 17, MySQL 8.4 and MongoDB 7 containers, including writer accounts.
- **Postman-style requests** (`request.py`): auth (none, Bearer, API key in a named header or
  query param, Basic), headers and query params for both API connectors. Secret values
  (and any header/param whose name looks secret) go to the encrypted vault, never plain config.
- **Power users**: Write SQL mode (`sqlwork.py`): safety rules, then PostgreSQL EXPLAIN for exact
  line/column errors (never executes); AI suggestions filtered against PostgreSQL's verdict; runs are
  read-only, rolled back, saved as answers. `GET /schema` shows tables, columns and sample rows; hidden
  columns stay hidden unless asked for.
- **People control the look**: per-answer chart views (`questions.view`), dashboard layouts
  (`datasets.layout`, `tenants.combined_layout`; migration 013) with stable card ids from the query
  hash (`layout.py`): order, size, chart type/axis/series, hidden cards.
- **Dashboard by request** (`commands.py`): "add a chart of…", "remove/hide…", "make … a bar chart",
  "move … to the top". Rules read most requests deterministically; the model handles the rest and new
  charts; only cards it was shown can be touched; every change returns the previous layout for Undo.
  "… as a pie chart" and "… and pin it" in ordinary questions set the chart and pin the answer.
- **Cache Components keeps visited pages alive.** Pages that navigate away after finishing a flow must
  reset their own state first (Add data, uploader); the Add data tab is derived from the URL.
- Fixed while documenting: uploads with a yes/no column failed (`MIN(boolean)`), plural/“total total”
  wording in suggestions, connector forms autofilling saved logins.
- **The model names charts; code decides what they compute (titles.py).** Each chart carries facts
  (measure, aggregation, grouping, grain, top-N). The model writes a title and a "what this shows" line
  from those facts; every name is checked: no numbers (data refreshes) except a real top-N, a row count
  can't name a measure, a total must name what it totals, no invented periods, bars must name their
  grouping, and no words that belong to a neighbouring chart (the 7B model shifts names by one chart).
  Failures fall back to pamoq's own wording from the facts; subtitles that repeat the title are dropped.
  Applies to dashboards, comparisons and answers (presenter); `questions.subtitle` (migration 012).
- **Relating datasets (2026-11-15).** `links.py` compares real values between every pair of a workspace's
  datasets (trimmed lower-case text, and digits-only for codes like ADLZ1390 ↔ 1390). `key` links = the
  same records (one side unique); `shared` = the same groupings. Coincidences are filtered by rules
  (counting numbers 1..N need agreeing names; digits never match counting numbers; yes/no columns never
  link; a bare `id` takes its route/dataset name) before the AI describes each link and flags doubtful
  ones. People confirm links on /app/compare; `sqlguard.check_joins` only lets raw rows of two tables join
  on a confirmed key link (aggregated CTEs may always be combined). Detection reruns after every import.
- **Questions across datasets** use the same agent pipeline with all ready datasets plus the confirmed
  links. Two pipeline fixes came out of testing: `ROUND(x, n)` is rewritten to cast to numeric (the 7B
  model wasted rounds on it), and an empty result the reviewer approved skips the AI verifier ("nothing
  matches" is a real answer). 160 s → 36 s on the test question; eval still 12/12.
- **Side-by-side comparison** (`compare.py`) is SQL pamoq writes: each dataset aggregated alone (by month,
  shared column or total) and stacked, never joined. Measures of different kinds (money vs units, or two
  named currencies) are shown as each dataset's share of its own total, never on one scale; totals in
  different units become a table. Results are questions with `dataset_id NULL`, pinnable to the combined
  dashboard (`GET /across/dashboard`).
- **API with several routes** (`connectors.ApiRoutes`): base URL + key + routes (one per line). `{id}`
  routes are fetched per parent record (capped at 200) and tagged `<parent>_<key>` so links find them.
  Paging style is guessed per route. Same SSRF guard as other connectors.
- **Connector forms never use type="password".** Chrome autofilled a saved login into "base address +
  API key"; keys are now masked text fields with password-manager ignore hints.
- **Dashboards are drawn by pamoq, not embedded (2026-11-15).** Static embeds in Metabase OSS always show
  "Powered by Metabase" and set a long-lived `metabase.DEVICE` cookie. Cards are now stored on the dataset
  (`datasets.dashboard`, migration 010) and `GET /datasets/{id}/dashboard` runs them through the SQL gates
  as the tenant's read-only role (one connection, savepoint per card, always rolled back). Pinned answers
  are `questions.pinned_at`. CSP now has `frame-src 'none'`. Metabase stays in the stack, with each tenant
  still registered, as an optional data catalogue; nothing user-facing depends on it.
- **Misplaced data is put back by pattern (realign.py).** Each column's dominant pattern (phone, date,
  number, code, email, link, text) is learned; rows shifted by whole columns are shifted back, and a single
  stray value moves into the one empty column of its row whose pattern it matches. Ambiguous cases and
  pasted junk rows are left alone. Every move is in the cleaning record with before/after per cell.
- **Account menu, not nav details.** Avatar menu (profile, password, settings, privacy, sign out); public
  pages detect the session client-side and switch CTAs. `PATCH /account`, `POST /account/password`
  (checks current password, applies the policy, signs out other sessions).
- **Starter dashboards are pamoq's own** (`autodash.py`), not Metabase x-rays. X-rays guess table types from
  column names and produced 3 weak cards for a sales file; pamoq's rules (KPIs, trend over time, breakdowns)
  produced 8 useful ones. Cards are native-SQL Metabase questions, the same mechanism the AI will use.
- **No Metabase groups/permissions per tenant.** Tenants never log into Metabase; isolation is the tenant's
  own read-only DB role plus pamoq only signing embeds for the tenant's own dashboards.
- **Embeds load from Metabase in the browser.** In production, expose only Metabase's embed paths
  (`/embed/*`, `/api/embed/*`, `/app/*` assets) through the reverse proxy, never the admin UI or API.
- **Dev: web app runs on the host** (`make dev`) for fast reloads; `docker compose --profile web up` runs it in Docker.

- **Ollama needs native (JSON-schema) structured output.** Tool-call output failed with Qwen 7B; `LLM_OUTPUT_MODE`
  switches modes per provider (try `tool` on OpenRouter).
- **Unrequested-filter check** (`sqlguard.unrequested_filters`): small models silently added filters such as
  `returned = 'no'`, changing answers. Code now sends those back to the model; this took eval from 10/12 to 12/12.
- **Answer charts are hand-drawn SVG** following the dataviz skill (validated palette in `globals.css`,
  thin marks, crosshair tooltips, table view for every chart, share-of-whole as a segmented bar, not a pie).
- **Data protection:** the model sees table structure + sample category values; result rows are sent only to write
  the one-sentence answer (`LLM_SEES_RESULTS=false` turns that off).

- **Connector loads run as the tenant's loader role** (dlt connects with `options=-c role=<loader>`), so new
  tables are tenant-owned and readable by its reader role with no extra grants.
- **Stripe removed** (2026-11-14): not relevant for the African market. Paystack and Flutterwave
  instead (see 2026-11-18).
- **SSRF protection** (`netguard.py`): the URL connector refuses private/loopback/link-local/reserved
  addresses on every hop, including redirects and dlt's follow-up page requests.
- **Starter dashboards average ratings/percentages/scores** instead of summing them; suggestions use real
  category columns (not yes/no or near-unique text).
- **Database replicas** (2026-11-18, `replica.py`): "copy" mode became "replica". Each table is kept in sync
  the lightest way it allows: change log (MongoDB change streams; PostgreSQL logical decoding read with SQL
  functions in a read-only session, slot advanced only after the changes are stored), changed rows
  (`updated_at`-style column with a 10-minute overlap, or PostgreSQL `xmin`; deletes found by an hourly
  primary-key comparison), or an hourly full re-read swapped in at once. Changes are applied idempotently,
  collapsed per key. Tested live: inserts/updates/deletes, TOAST, new columns, slow transactions, a lost
  slot and keyless published tables. Decided against: native PostgreSQL subscriptions (identical schema
  names, warehouse superuser, password in plain text in pg_subscription) and MySQL binlog
  (`REPLICATION SLAVE` is global and exposes every database on the server). Limits: 5M rows/table and
  1 GB/workspace (`REPLICA_MAX_ROWS`, `REPLICA_MAX_MB`). Replicas may sync every 5/15/30 minutes.
- **Metabase removed** (2026-11-18). Since pamoq draws its own dashboards (2026-11-15), Metabase only
  provisioned connections nobody used, yet it needed ~1.4 GB of memory, more than a small server has.
  Gone: the service, its database and settings, the bootstrap and health check, the embed signer, and the
  `metabase_*` columns (migration 016).
- **Small-server production** (2026-11-18, `docker-compose.prod.yml`, `docs/DEPLOY.md`): standalone Next.js
  build (`output: "standalone"`), non-root images, tuned Postgres, memory limits, 4-connection pools,
  `MALLOC_ARENA_MAX=2`, log rotation. Measured: ~225 MB idle, ~620 MB peak on a 300k-row upload.
  Found and fixed on the way: the web rewrite cut uploads over 10 MB (`proxyClientMaxBodySize`), and
  cleaning took 9 s for 60k rows (`realign.kind` now cached; date parsing skips values without digits: 7x).
- **Sync worker** (`SYNC_RUNNER=worker`, `python -m pamoq.worker`): the api hands syncs over by marking
  them due; workers poll every 5 s, claim atomically and report a heartbeat shown in /health.
- **Incremental syncs**: JSON links/APIs can merge by id with a "changed since" parameter (newest cursor
  remembered in `connections.sync_state`, weekly full reload for deletions; dlt's staging schema is
  created by the admin, owned by the loader). Sheets and CSV links are fingerprinted: unchanged content
  isn't reloaded or re-analysed.
- **Payments** (2026-11-18, `payments.py`): Paystack and Flutterwave, fixed API hosts, GET only, Paystack
  subunits converted, incremental by created date with a 2-day overlap. Neither offers read-only keys:
  the form and docs say so plainly. M-Pesa Daraja can't list past transactions, so M-Pesa comes in as
  Org Portal statements: the reader skips title blocks above a table (CSV and Excel).
- **Sign in with Google** (`google_signin.py`): OIDC code flow with PKCE, state and nonce in an
  encrypted cookie; ID token verified against Google's keys (issuer, audience, expiry, verified email).
  Existing accounts are linked by email on first use; new people finish with country and terms.
- **No landing page in the app** (2026-11-18): `/` goes to the workspace (signed-out → sign-in); the
  marketing site is hosted separately. Sign-up is one screen; signed-in visitors skip sign-in/sign-up.
- **Dashboard first, AI second**: the rules' dashboard is shown in ~1.5 s, the AI plan (90 s limit)
  and chart names (40 s limit) replace it in the background unless the layout was changed meanwhile.
  Before, people waited for two model calls (1–2 minutes on a local model).
- **Robustness found in a full pass**: long work no longer uses FastAPI BackgroundTasks (they held the
  keep-alive connection, so the next proxied request waited or dropped); builds interrupted by a
  restart resume on startup; at most N uploads processed at once; abandoned upload previews are
  deleted after 6 hours; country names render in the browser only (server and browser ICU differ,
  which broke hydration); network errors and expired sessions get plain messages and a sign-in
  redirect; Google-only accounts can set a password. `scripts/deploy.sh` builds amd64 images locally,
  ships them over SSH and pins versions on the server.
- **Not yet**: other OAuth providers, password reset for Google-only accounts (they have none),
  pushing M-Pesa payments in real time (needs a public callback URL per business).

## Phases

### Phase 0: Foundation
- Repo, Compose stack (Postgres, Metabase, api, web), `.env.example`
- api automatically runs Metabase's first-time setup (`/api/setup`), creates an admin service account and turns on embedding
- `GET /health` checks Postgres, Metabase and Ollama
- **Done when:** `docker compose up` gives a web page showing all services green

### Phase 1: Upload → dashboard (the core loop)
- Simple sign-up/login (email + password, httpOnly session cookie); a tenant is created on sign-up
- Tenant provisioning (schema, roles, Metabase connection/collection/group) as described above
- Upload CSV/Excel → preview with detected column types → confirm → load into the tenant schema
- Metabase syncs the table → pamoq requests an **x-ray** (auto-generated dashboard) → saves it → shows it embedded
- **Done when:** a new user uploads a CSV and sees a dashboard within a minute, with no configuration

### Phase 2: Ask questions (local AI)
- PydanticAI agent: question + tenant schema (+ column samples) → typed output `{sql, chart_type, title, explanation}`
- Guardrails: sqlglot validation, read-only role, 15 s timeout, 5k row cap, one retry with the error message
- Answer is saved as a Metabase native question → embedded chart, plus a "Pin to dashboard" button
- Model config: `LLM_BASE_URL=http://host.docker.internal:11434/v1`, `LLM_MODEL=qwen2.5-coder:7b`
- A small evaluation set (questions + expected results) to measure SQL accuracy as we change prompts or models

### Phase 3: Connect platforms
- "Connections" page: pick a platform → paste API key (OAuth later) → test → save encrypted
- dlt pipelines per source (Google Sheets, generic REST), loaded into the tenant schema
- Scheduled syncs (APScheduler in the api to start; a separate worker later), sync status and errors shown in the UI
- Agents only for the hard cases (messy APIs, mapping fields)

### Phase 4: Production readiness
- Switch to OpenRouter (env only), zero-data-retention providers, per-tenant "no external AI" switch
- By default the AI sees the table structure and summary numbers, not raw rows
- Audit log, data export/delete (GDPR), backups, rate limits
- Deployment (single VM with Compose first), HTTPS, secrets manager

### Later
OAuth connectors, a self-hosted model in prod for privacy-sensitive tenants, natural-language dashboard building,
alerts/scheduled reports, team members per tenant.

## Known limits of Metabase OSS (accepted)
- Static embeds are view-only and show a "Powered by Metabase" badge (no longer used: pamoq draws its own dashboards)
- No interactive embedding: exploration happens in pamoq's own UI (the Ask feature)
- No row-level security: covered by schema-per-tenant + a separate Metabase connection per tenant

## Prerequisites
- Docker ✔, Node 24 ✔, Ollama ✔ (`qwen2.5-coder:7b` pulled) ✔
- `uv` to install (`brew install uv`); it manages Python 3.12 for us (the system Python is 3.9)
- `git init` the repo
