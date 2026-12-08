#!/usr/bin/env bash
# Keep the previous app pair alive for requests already accepted by nginx and long-running jobs.
set -euo pipefail
old_api=${1:?}
old_web=${2:?}
old_network=${3:?}
sleep 300
for ((i=0;i<180;i++)); do
  active=$(docker exec pamoq-postgres-1 psql -U pamoq -d pamoq_app -X -A -t -c \
    "SELECT (SELECT count(*) FROM connections WHERE status = 'syncing') + (SELECT count(*) FROM datasets WHERE status IN ('loading','analysing','building'))" 2>/dev/null || echo 1)
  if [[ "$active" == 0 ]]; then
    # Give a model request accepted just before the check time to finish.
    sleep 30
    active=$(docker exec pamoq-postgres-1 psql -U pamoq -d pamoq_app -X -A -t -c \
      "SELECT (SELECT count(*) FROM connections WHERE status = 'syncing') + (SELECT count(*) FROM datasets WHERE status IN ('loading','analysing','building'))" 2>/dev/null || echo 1)
    [[ "$active" == 0 ]] || continue
    docker stop -t 900 "$old_web" "$old_api" >/dev/null
    docker rm "$old_web" "$old_api" >/dev/null
    if [[ "$old_network" != pamoq_default ]]; then
      docker network disconnect "$old_network" pamoq-postgres-1 >/dev/null 2>&1 || true
      docker network rm "$old_network" >/dev/null 2>&1 || true
    fi
    echo "Previous app pair retired after active work completed."
    exit 0
  fi
  sleep 30
done
echo "Previous app pair still has active work; left running for inspection."
