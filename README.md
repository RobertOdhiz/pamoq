# pamoq

Understand your data without writing code. Connect your tools or upload a file, and pamoq builds
dashboards and answers questions in plain language. Everything runs on PostgreSQL, a Python API and a Next.js web app.

See [docs/PLAN.md](docs/PLAN.md) for the architecture and roadmap.

## Run locally

Prerequisites are Docker Desktop, [uv](https://docs.astral.sh/uv/), and Node 24.
Use a [Groq API key](https://console.groq.com/keys) for hosted analysis or [Ollama](https://ollama.com) for local testing.

```bash
make setup   # creates .env with generated secrets
# Add platform API keys in .env for hosted analysis.
make up      # starts Postgres and the api (then `make web` for the web app)
```

Open http://localhost:3000. The status page goes green once everything is ready.

| Service | URL | Notes |
|---|---|---|
| Web app | http://localhost:3000 | What users see |
| API | http://localhost:8000/docs | FastAPI, interactive docs |
| Postgres | localhost:5433 | User `pamoq`, password in `.env` |

Other commands: `make logs`, `make test`, `make lint`, `make down`, `make reset` (deletes all local data).

For the Ubuntu deployment command and GitHub Actions setup, see [docs/DEPLOY.md](docs/DEPLOY.md). Collect production credentials using [INTEGRATIONS.md](INTEGRATIONS.md).

## Sign-in configuration

Set `BREVO_API_KEY` and `BREVO_SENDER_EMAIL` in `.env` for one-time email links.
For Google, set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` and register
`{PUBLIC_URL}/api/v1/auth/google/callback` as the Google OAuth redirect URI. New users accept the terms when they finish creating an account.

## Connections

Users link tools on the **Connections** page: Google Sheets (shared with a service account, or a public
link) or any JSON/CSV URL. To give pamoq its own Google service account, set `GOOGLE_SERVICE_ACCOUNT` in
`.env` to the JSON key (or a path to it); workspaces can also add their own under **Settings**. Keys are encrypted with `PAMOQ_MASTER_KEY` and never returned to the browser.
Syncs run on each connection's schedule (checked every 5 minutes) or via **Sync now**.

## AI providers

In **Settings → AI providers**, workspace members can link Claude, ChatGPT (OpenAI),
Groq, OpenRouter, or Gemini using a provider API key. Connecting runs a test prompt and saves
the key only after the test succeeds. The first linked provider becomes primary. Members can
switch to any linked provider or select **Platform AI** there at any time.

### Platform configuration

Set `LLM_PROVIDER=hosted` in `.env` and add `GROQ_API_KEY`, `OPENROUTER_API_KEY`,
and `GEMINI_API_KEY`. The platform tries configured providers in `PLATFORM_MODEL_ORDER`
(default `["groq","openrouter","gemini"]`) and moves to the next on quota, connectivity,
or provider availability errors. Override model IDs with `GROQ_MODEL`, `OPENROUTER_MODEL`,
and `GEMINI_MODEL`. Run `docker compose up -d api` after changing `.env`.

Set `LLM_PROVIDER=ollama` and run `make setup` to use the local model as Platform AI for testing.
`LLM_PROVIDER=groq` remains available for a Groq-only platform.

Hosted analysis sends prompts, schema context, and sampled values to the selected provider.
`LLM_SEES_RESULTS=false` omits query result samples from verification and summary prompts.
