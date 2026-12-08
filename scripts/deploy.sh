#!/usr/bin/env bash
# Build and ship a verified checkout over SSH. Runs without production app credentials.
set -euo pipefail
cd "$(dirname "$0")/.."

: "${DEPLOY_HOST:?Set DEPLOY_HOST to the VPS login, e.g. deploy@pamoq.com}"
revision=${DEPLOY_REVISION:-$(git rev-parse HEAD)}
platform=${DEPLOY_PLATFORM:-linux/amd64}
if [[ ! "$revision" =~ ^[a-f0-9]{40}$ ]]; then
  echo "DEPLOY_REVISION must be a full Git commit SHA." >&2
  exit 1
fi
attempt=${DEPLOY_ATTEMPT:-$(date -u +%Y%m%d%H%M%S)-$$}
if [[ ! "$attempt" =~ ^[0-9-]{1,40}$ ]]; then
  echo "DEPLOY_ATTEMPT must use only digits and hyphens." >&2
  exit 1
fi
tag="$revision-$attempt"
ssh_opts=(-p "${DEPLOY_PORT:-22}" -o BatchMode=yes -o StrictHostKeyChecking=yes)
if [[ -n "${DEPLOY_IDENTITY:-}" ]]; then
  ssh_opts+=(-i "$DEPLOY_IDENTITY" -o IdentitiesOnly=yes)
fi
remote() { ssh "${ssh_opts[@]}" -- "$DEPLOY_HOST" "$@"; }

docker buildx build --platform "$platform" -t "pamoq-api:$tag" --load apps/api
docker buildx build --platform "$platform" -t "pamoq-web:$tag" --load   -f apps/web/Dockerfile.prod --build-arg NEXT_PUBLIC_SITE_URL=https://pamoq.com apps/web

release=$(remote "test -f /opt/pamoq/.env.prod && mktemp -d /opt/pamoq/releases/$tag.XXXXXX")
if [[ ! "$release" =~ ^/opt/pamoq/releases/$tag\.[A-Za-z0-9]+$ ]]; then
  echo "The VPS did not return a valid release directory." >&2
  exit 1
fi
tar -cf - docker-compose.prod.yml docker-compose.vps.yml infra/caddy/Caddyfile   infra/postgres/init.sh scripts/activate-release.sh scripts/activate-live-release.sh scripts/retire-live-slot.sh |
  remote "tar -xf - -C '$release'"
printf 'PAMOQ_API_IMAGE=pamoq-api:%s\nPAMOQ_WEB_IMAGE=pamoq-web:%s\n' "$tag" "$tag" |
  remote "umask 077; cat > '$release/images.env'"

docker save "pamoq-api:$tag" "pamoq-web:$tag" | gzip -1 | remote "docker load"
remote "bash '$release/scripts/activate-release.sh' '$release'"
