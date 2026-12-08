#!/usr/bin/env bash
# Install the runtime and deploy the current checkout to https://pamoq.com.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

if [[ $EUID != 0 ]]; then
  echo "Run with sudo from your VPS deployment account." >&2
  exit 1
fi
source /etc/os-release
if [[ "$ID" != ubuntu || "$VERSION_ID" != 24.04 ]]; then
  echo "This bootstrap requires Ubuntu 24.04 LTS." >&2
  exit 1
fi

root=/opt/pamoq
deploy_user=${SUDO_USER:-root}
deploy_group=$(id -gn "$deploy_user")
env_source=${1:-.env.prod}
if [[ ! -f "$root/.env.prod" && ! -f "$env_source" ]]; then
  echo "Copy .env.prod.example to .env.prod on this VPS, then fill in the credentials." >&2
  exit 1
fi

install -d -m 700 -o "$deploy_user" -g "$deploy_group" "$root" "$root/releases"
if [[ ! -f "$root/.env.prod" ]]; then
  install -m 600 -o "$deploy_user" -g "$deploy_group" "$env_source" "$root/.env.prod"
fi
chown "$deploy_user:$deploy_group" "$root/.env.prod"
chmod 600 "$root/.env.prod"

if ! command -v curl >/dev/null || ! command -v python3 >/dev/null; then
  apt-get update
  apt-get install -y ca-certificates curl python3
fi

if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1 ||
   ! docker buildx version >/dev/null 2>&1; then
  apt-get update
  apt-get install -y ca-certificates curl
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  cat >/etc/apt/sources.list.d/docker.sources <<APT
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
APT
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
if [[ "$deploy_user" != root ]]; then
  usermod -aG docker "$deploy_user"
fi

# Fill empty installation secrets without evaluating the dotenv file as shell code.
python3 - "$root/.env.prod" <<'PY'
import base64
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

path = Path(sys.argv[1])
contents = path.read_text()
if path.stat().st_size and not contents.endswith("\n"):
    contents += "\n"
for name, value in {
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    "PAMOQ_MASTER_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
}.items():
    pattern = rf"^[ \t]*{name}[ \t]*=[^\n]*"
    matches = list(re.finditer(pattern, contents, re.MULTILINE))
    if not matches:
        contents += f"{name}={value}\n"
    elif not matches[-1].group().split("=", 1)[1].split("#", 1)[0].strip(" \t'\""):
        match = matches[-1]
        contents = contents[:match.start()] + f"{name}={value}" + contents[match.end():]

stat = path.stat()
with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
    output.write(contents)
    os.fchown(output.fileno(), stat.st_uid, stat.st_gid)
os.replace(output.name, path)
PY

tag="bootstrap-$(date -u +%Y%m%d%H%M%S)-$$"
release=$(mktemp -d "$root/releases/$tag.XXXXXX")
tar -cf - docker-compose.prod.yml docker-compose.vps.yml infra/caddy/Caddyfile   infra/postgres/init.sh scripts/activate-release.sh scripts/activate-live-release.sh scripts/retire-live-slot.sh | tar -xf - -C "$release"
printf 'PAMOQ_API_IMAGE=pamoq-api:%s\nPAMOQ_WEB_IMAGE=pamoq-web:%s\n' "$tag" "$tag" > "$release/images.env"
chown -R "$deploy_user:$deploy_group" "$release"
touch "$root/.deploy.lock"
chown "$deploy_user:$deploy_group" "$root/.deploy.lock"
bash "$release/scripts/activate-release.sh" "$release" --check-config

docker buildx build --load -t "pamoq-api:$tag" apps/api
docker buildx build --load -t "pamoq-web:$tag" -f apps/web/Dockerfile.prod   --build-arg NEXT_PUBLIC_SITE_URL=https://pamoq.com apps/web
if [[ "$deploy_user" == root ]]; then
  bash "$release/scripts/activate-release.sh" "$release"
else
  runuser -u "$deploy_user" -- bash "$release/scripts/activate-release.sh" "$release"
fi
