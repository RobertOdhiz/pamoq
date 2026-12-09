#!/usr/bin/env bash
# Run the tagged release against a disposable database before contacting production.
set -euo pipefail
cd "$(dirname "$0")/.."
tag=${1:?Release tag required}
name="pamoq-smoke-$$"

cleanup() {
  local code=$?
  if [[ "$code" != 0 ]]; then
    for service in postgres api web; do docker logs --tail 80 "$name-$service" 2>&1 || true; done
  fi
  docker rm -f -v "$name-web" "$name-api" "$name-postgres" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
}
trap cleanup EXIT

wait_for() {
  for ((attempt=0; attempt<45; attempt++)); do
    if "$@" >/dev/null 2>&1; then return; fi
    sleep 2
  done
  echo "Timed out waiting for $1." >&2
  return 1
}

docker network create "$name" >/dev/null
docker run -d --name "$name-postgres" --network "$name" --network-alias postgres \
  -e POSTGRES_USER=pamoq -e POSTGRES_PASSWORD=ci-only \
  -v "$PWD/infra/postgres/init.sh:/docker-entrypoint-initdb.d/10-pamoq.sh:ro" postgres:17 >/dev/null
wait_for docker exec "$name-postgres" pg_isready -h 127.0.0.1 -U pamoq -d pamoq_app

master_key=$(python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())')
docker run -d --name "$name-api" --network "$name" --network-alias api \
  -e "MASTER_KEY=$master_key" -e SYNC_RUNNER=worker \
  -e APP_DATABASE_URL=postgresql://pamoq:ci-only@postgres:5432/pamoq_app \
  -e WAREHOUSE_DATABASE_URL=postgresql://pamoq:ci-only@postgres:5432/pamoq_warehouse \
  "pamoq-api:$tag" >/dev/null
docker run -d --name "$name-web" --network "$name" -p 127.0.0.1::3000 \
  -e API_URL_INTERNAL=http://api:8000 "pamoq-web:$tag" >/dev/null
base="http://$(docker port "$name-web" 3000/tcp)"

health() {
  curl -fsS --max-time 10 "$base/api/health" | python3 -c '
import json, sys
services = json.load(sys.stdin)["services"]
sys.exit(not all(services[name]["ok"] for name in ("app_db", "warehouse")))
'
}
wait_for health
curl -fsS --max-time 15 "$base/login" >/dev/null
curl -fsS --max-time 15 "$base/app/dashboards" >/dev/null
curl -fsS --max-time 15 "$base/app/invitations/00000000-0000-0000-0000-000000000000" >/dev/null
test "$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "$base/api/v1/connections")" = 401
docker exec "$name-postgres" psql -U pamoq -d pamoq_app -XAtqc \
  "SELECT to_regclass('workspace_invitation_receipts') IS NOT NULL" | grep -qx t
echo "Container smoke tests passed for sign-in, dashboards, API access and database migrations."
