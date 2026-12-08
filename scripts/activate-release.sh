#!/usr/bin/env bash
# Run on the VPS with a staged release containing both tagged images.
set -euo pipefail
umask 077

root=/opt/pamoq
release=$(realpath "${1:?Release directory required}")
case "$release" in
  "$root"/releases/*) ;;
  *) echo "Release directory must be under $root/releases" >&2; exit 1 ;;
esac

# Existing installs behind the external nginx edge use an overlapping pair. Never restart
# the shared Postgres container or kill a model request during an application release.
if [[ "${2:-}" != "--check-config" && -e "$root/current" && -f "$root/edge.compose.yml" ]]; then
  exec bash "$(dirname "$0")/activate-live-release.sh" "$release"
fi

exec 9>"$root/.deploy.lock"
flock 9

compose() {
  local dir=$1
  shift
  local edge="$dir/docker-compose.vps.yml"
  if [[ -f "$root/edge.compose.yml" ]]; then
    edge="$root/edge.compose.yml"
  fi
  docker compose --project-directory "$dir" --env-file "$root/.env.prod"     --env-file "$dir/images.env" -f "$dir/docker-compose.prod.yml"     -f "$edge" "$@"
}

# Compose parses dotenv quoting and interpolation. Keep config output, which contains secrets, out of logs.
check_config() {
  compose "$release" config --format json | python3 -c '
import json, sys
env = json.load(sys.stdin)["services"]["api"]["environment"]
required = ("DATA_REGION", "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET",
            "BREVO_API_KEY", "BREVO_SENDER_EMAIL")
missing = [name for name in required if not (env.get(name) or "").strip()]
if env.get("PUBLIC_URL") != "https://pamoq.com":
    missing.append("PAMOQ_URL=https://pamoq.com")
if env.get("LLM_PROVIDER") != "hosted":
    missing.append("LLM_PROVIDER=hosted")
try:
    order = json.loads(env["PLATFORM_MODEL_ORDER"])
    if (not isinstance(order, list) or not all(p in ("groq", "openrouter", "gemini") for p in order)
            or not any(env.get(p.upper() + "_API_KEY", "").strip() for p in order)):
        missing.append("PLATFORM_MODEL_ORDER with at least one configured provider")
except (KeyError, TypeError, ValueError):
    missing.append("valid PLATFORM_MODEL_ORDER JSON")
if (problems := ", ".join(missing)):
    sys.exit("Complete /opt/pamoq/.env.prod: " + problems)
'
}

public_health() {
  local base=https://pamoq.com
  local curl_options=(--noproxy pamoq.com --resolve pamoq.com:443:127.0.0.1 -fsS --max-time 12)
  if [[ -f "$root/edge.compose.yml" ]]; then
    base="http://127.0.0.1:${PAMOQ_PORT:-3000}"
    curl_options=(--noproxy 127.0.0.1 -fsS --max-time 12)
  fi
  curl "${curl_options[@]}" "$base/login" >/dev/null &&
  curl "${curl_options[@]}" "$base/api/v1/auth/google/config" |
    python3 -c 'import json,sys; sys.exit(not json.load(sys.stdin).get("enabled"))' &&
  curl "${curl_options[@]}" "$base/api/health" |
    python3 -c '
import json, sys
services = json.load(sys.stdin).get("services", {})
sys.exit(not all(services.get(name, {}).get("ok") for name in ("app_db", "warehouse")))
'
}

if [[ "${2:-}" == "--check-config" ]]; then
  check_config
  exit
fi

check_config
previous=$(readlink "$root/current" || true)
runner=$(compose "$release" config --format json |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["api"]["environment"]["SYNC_RUNNER"])')

start_release() {
  local dir=$1
  shift
  if [[ "$runner" == worker ]]; then
    set -- --profile worker
  fi
  compose "$dir" "$@" up -d --wait --wait-timeout 300 --remove-orphans
}

echo "Starting release ${release##*/}"
if start_release "$release"; then
  for ((attempt=0; attempt<24; attempt++)); do
    if public_health 2>/dev/null; then
      ln -s "$release" "$root/.current.$$"
      mv -Tf "$root/.current.$$" "$root/current"
      echo "Verified application readiness."
      exit 0
    fi
    sleep 5
  done
fi

echo "Release verification failed for $release." >&2
if [[ -n "$previous" && "$previous" != "$release" && -d "$previous" ]]; then
  echo "Restoring the previous application images." >&2
  if ! start_release "$previous"; then
    echo "Rollback also failed. Inspect the VPS before deploying again." >&2
  fi
fi
exit 1
