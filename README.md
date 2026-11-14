# pamoq

Understand your data without writing code. Connect your tools or upload a file, and pamoq builds
dashboards and answers questions in plain language. Open-source Metabase is the analytics engine underneath.

See [docs/PLAN.md](docs/PLAN.md) for the architecture and roadmap.

## Run locally

Prerequisites: Docker Desktop, [Ollama](https://ollama.com), [uv](https://docs.astral.sh/uv/), Node 24.

```bash
make setup   # once: creates .env with generated secrets, pulls the Ollama model
make up      # starts Postgres, Metabase, the api and the web app
```

Open http://localhost:3000. The status page goes green once everything is ready (Metabase takes 1–2 minutes on first start).

| Service | URL | Notes |
|---|---|---|
| Web app | http://localhost:3000 | What users see |
| API | http://localhost:8000/docs | FastAPI, interactive docs |
| Metabase | http://localhost:3030 | Internal; set up automatically. Admin login is in `.env` |
| Postgres | localhost:5433 | User `pamoq`, password in `.env` |

Other commands: `make logs`, `make test`, `make lint`, `make down`, `make reset` (deletes all local data).

## Switching the AI model

pamoq talks to any OpenAI-compatible endpoint. To change the model, edit `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`
in `.env`, then run `docker compose up -d api`. Ollama is used for local development; OpenRouter is planned for production.
