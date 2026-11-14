.PHONY: setup dev up web down logs ps test eval lint reset

setup:            ## One-time: create .env with secrets, check Ollama
	./scripts/setup.sh

dev: up web      ## Start everything: backend in Docker, web app on the host

up:               ## Start the backend (Postgres, Metabase, api) in Docker
	docker compose up -d --build
	@echo "api → http://localhost:8000/docs   (Metabase first start takes 1–2 min)"

web:              ## Run the web app with hot reload → http://localhost:3000
	cd apps/web && npm install --silent && npm run dev

down:             ## Stop the stack (keeps data)
	docker compose down

logs:             ## Follow logs
	docker compose logs -f --tail=100

ps:
	docker compose ps

test:             ## Run tests
	cd apps/api && uv run pytest -q

eval:             ## AI accuracy on the sample dataset: make eval EMAIL=you@x.com DATASET="Sales 2025"
	docker compose exec api python -m pamoq.evals --email "$(EMAIL)" --dataset "$(DATASET)"

lint:
	cd apps/api && uv run ruff check src tests
	cd apps/web && npm run lint

reset:            ## Stop and DELETE all local data (Postgres + Metabase)
	docker compose down -v
