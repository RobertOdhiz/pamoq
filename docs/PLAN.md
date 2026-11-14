# pamoq — Build Plan

pamoq is a self-hosted data analysis platform. Users connect their tools (API keys / OAuth) or upload files,
and get dashboards and plain-language answers without needing to know SQL.
**Metabase (open source, unmodified)** is the analytics engine underneath; pamoq builds the parts
Metabase charges for.

## Principles

1. **Start simple, then improve.** Every phase ends with something that works end to end.
2. **Non-technical first.** The default path is: upload → see a dashboard → ask a question. No setup screens.
3. **Customers are separated at the database level**, not just in app code.
4. **The AI model is a config setting.** Ollama locally, OpenRouter in prod, same code.
5. **Metabase stays unmodified** (AGPL). We only talk to it through its REST API and static embedding.

## Architecture

```
Browser ── web (Next.js) ──► api (FastAPI) ──┬─► Postgres: pamoq_app       (users, tenants, encrypted credentials)
              │                              ├─► Postgres: pamoq_warehouse (one schema + read-only role per tenant)
              │                              ├─► Metabase REST API          (provisioning, saved questions, x-rays)
              │                              └─► LLM (OpenAI-compatible): Ollama local → OpenRouter prod
              └── static-embed iframes (signed JWT) ◄── Metabase OSS ──► pamoq_warehouse
```

| Piece | Choice | Why |
|---|---|---|
| Analytics engine | Metabase OSS (Docker) | Query engine, charts, auto-generated "x-ray" dashboards, static embedding, all free |
| Backend | Python 3.12, FastAPI, SQLAlchemy, managed with `uv` | Same language as PydanticAI and dlt |
| AI agents | PydanticAI over an OpenAI-compatible endpoint | Ollama and OpenRouter both expose `/v1` with the same format; swapping models changes only env vars |
| Local models | Ollama on the host (not in Docker, so it can use the Metal GPU). Already installed: `qwen2.5-coder:7b` for SQL | 16 GB M4 runs 7B models comfortably |
| SQL safety | `sqlglot` parse + allowlist (SELECT only), read-only tenant role, statement timeout, row limit | AI-written SQL is never trusted |
| Connectors | `dlt` (data load tool) | Ready-made Stripe, Shopify, HubSpot, Google Sheets and REST API sources |
| File uploads | `polars` for CSV/Excel with type detection and preview | Fast, good type inference |
| Frontend | Next.js + Tailwind + shadcn/ui | Polished UI quickly |
| Secrets | Envelope encryption (`cryptography`), master key from env now, secrets manager in prod | API keys are never returned to the browser |
| Local stack | Docker Compose: postgres, metabase, api, web | One command: `docker compose up` |

### How customers stay separate

For each tenant, pamoq:
1. creates schema `t_<id>` in `pamoq_warehouse`, a write role (for loading data) and a read-only role (for querying)
2. registers a **separate Metabase database connection** that logs in as that tenant's read-only role
3. creates a Metabase collection + group for the tenant (the free per-database permissions cover this)
4. embeds only that tenant's dashboards, signing each embed URL server-side with the Metabase embedding secret

Metabase admin credentials and the embedding secret never leave the api service.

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
- [ ] **Phase 3** – Connect platforms (next)

### Decisions made during the build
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
- dlt pipelines per source (start with Google Sheets, Stripe, generic REST), loaded into the tenant schema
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
- Static embeds are view-only and show a "Powered by Metabase" badge
- No interactive embedding: exploration happens in pamoq's own UI (the Ask feature)
- No row-level security: covered by schema-per-tenant + a separate Metabase connection per tenant

## Prerequisites
- Docker ✔, Node 24 ✔, Ollama ✔ (`qwen2.5-coder:7b` pulled) ✔
- `uv` to install (`brew install uv`); it manages Python 3.12 for us (the system Python is 3.9)
- `git init` the repo
