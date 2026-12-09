#!/usr/bin/env bash
# Overlap two app pairs, switch nginx only after the candidate is healthy, then drain the old pair.
set -euo pipefail
umask 077

root=/opt/pamoq
release=$(realpath "${1:?Release directory required}")
case "$release" in "$root"/releases/*) ;; *) exit 1 ;; esac
route=/opt/mailcow-dockerized/data/conf/nginx/pamoq-origin.conf
proxy=mailcowdockerized-nginx-mailcow-1
[[ -f "$route" && -f "$release/images.env" && -d "$root/current" ]] || exit 1
source "$release/images.env"

exec 9>"$root/.deploy.lock"
flock 9
active=$(sed -n 's/.*proxy_pass http:\/\/172\.22\.1\.1:\(300[01]\);.*/\1/p' "$route" | head -1)
[[ "$active" == 3000 || "$active" == 3001 ]] || { echo "Cannot identify the active port" >&2; exit 1; }
next=$([[ "$active" == 3000 ]] && echo 3001 || echo 3000)
tag=${release##*/}
network="pamoq_next_${tag//-/_}"
api_name="pamoq-api-${tag}"
web_name="pamoq-web-${tag}"
old_api=pamoq-api-1
old_web=pamoq-web-1
old_network=pamoq_default
if [[ -f "$root/active-slot.env" ]]; then
  source "$root/active-slot.env"
  old_api=$ACTIVE_API
  old_web=$ACTIVE_WEB
  old_network=$ACTIVE_NETWORK
fi
docker container inspect "$old_api" "$old_web" >/dev/null
env_file=$(mktemp "$root/.api-env.XXXXXX")
switched=0
cleanup() {
  rm -f "$env_file"
  if [[ "$switched" == 0 ]]; then
    docker rm -f "$web_name" "$api_name" >/dev/null 2>&1 || true
    docker network disconnect "$network" pamoq-postgres-1 >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT
docker inspect "$old_api" --format '{{range .Config.Env}}{{println .}}{{end}}' > "$env_file"
docker network create "$network" >/dev/null
docker network connect --alias postgres "$network" pamoq-postgres-1
hosts=()
while IFS= read -r host; do [[ -z "$host" ]] || hosts+=(--add-host "$host"); done < <(
  docker inspect "$old_api" --format '{{range .HostConfig.ExtraHosts}}{{println .}}{{end}}')
mounts=(-v pamoq_uploads:/data/uploads -v pamoq_dlt:/data/dlt)
if [[ -f /etc/pamoq-quickdrop/dbconnect.py ]]; then
  mounts+=(-v /etc/pamoq-quickdrop/dbconnect.py:/app/src/pamoq/dbconnect.py:ro)
fi
docker run -d --name "$api_name" --network "$network" --network-alias api \
  --restart unless-stopped --memory 640m --env-file "$env_file" \
  -e RESUME_INTERRUPTED_ON_STARTUP=false -e RESET_STUCK_ON_STARTUP=false \
  "${hosts[@]}" "${mounts[@]}" "$PAMOQ_API_IMAGE" >/dev/null
for ((i=0;i<60;i++)); do
  if docker exec "$api_name" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/openapi.json',timeout=3)" >/dev/null 2>&1; then break; fi
  sleep 2
done
docker exec "$api_name" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/openapi.json',timeout=3)" >/dev/null
docker run -d --name "$web_name" --network "$network" --restart unless-stopped --memory 256m \
  -e NODE_OPTIONS=--max-old-space-size=160 -e API_URL_INTERNAL=http://api:8000 \
  -p "172.22.1.1:$next:3000" "$PAMOQ_WEB_IMAGE" >/dev/null

candidate="http://172.22.1.1:$next"
candidate_ready() {
  local options=(--noproxy '*' -fsS --max-time 8)
  curl "${options[@]}" "$candidate/login" >/dev/null &&
    curl "${options[@]}" "$candidate/app/dashboards" >/dev/null &&
    curl "${options[@]}" "$candidate/api/health" |
      python3 -c 'import json,sys; s=json.load(sys.stdin)["services"]; sys.exit(not all(s.get(k,{}).get("ok") for k in ("app_db","warehouse")))' &&
    [[ "$(curl --noproxy '*' -sS --max-time 8 -o /dev/null -w '%{http_code}' "$candidate/api/v1/connections")" == 401 ]]
}
for ((i=0;i<45;i++)); do
  if candidate_ready >/dev/null 2>&1; then break; fi
  sleep 2
done
if ! candidate_ready; then
  echo "Candidate failed readiness checks on port $next." >&2
  docker inspect --format '{{.Name}} {{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}}' \
    "$api_name" "$web_name" >&2
  exit 1
fi

cp -p "$route" "$release/pamoq-origin.conf.backup"
python3 - "$route" "$active" "$next" <<'PY'
from pathlib import Path
import sys
path, old, new = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
before = path.read_text()
needle = f"proxy_pass http://172.22.1.1:{old};"
if before.count(needle) != 1:
    raise SystemExit("Expected exactly one pamoq upstream")
path.write_text(before.replace(needle, f"proxy_pass http://172.22.1.1:{new};"))
PY
if ! docker exec "$proxy" nginx -t >/dev/null 2>&1 ||
   ! docker exec "$proxy" nginx -s reload >/dev/null 2>&1; then
  cp -p "$release/pamoq-origin.conf.backup" "$route"
  docker exec "$proxy" nginx -s reload >/dev/null 2>&1 || true
  exit 1
fi
if ! curl -fsS --max-time 12 -H 'Cache-Control: no-cache' https://pamoq.com/api/health |
     python3 -c 'import json,sys; d=json.load(sys.stdin); s=d.get("services",{}); sys.exit(not (d.get("status")=="ok" and s.get("app_db",{}).get("ok") and s.get("warehouse",{}).get("ok")))'; then
  cp -p "$release/pamoq-origin.conf.backup" "$route"
  docker exec "$proxy" nginx -s reload >/dev/null 2>&1 || true
  exit 1
fi
printf 'ACTIVE_API=%s\nACTIVE_WEB=%s\nACTIVE_NETWORK=%s\n' "$api_name" "$web_name" "$network" > "$root/active-slot.env"
ln -s "$release" "$root/.current.$$"
mv -Tf "$root/.current.$$" "$root/current"
switched=1
nohup bash "$release/scripts/retire-live-slot.sh" "$old_api" "$old_web" "$old_network" \
  > "$release/retire.log" 2>&1 < /dev/null &
echo "Traffic switched to $tag; previous requests and jobs are draining."
