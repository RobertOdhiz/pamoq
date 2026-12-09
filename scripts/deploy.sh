#!/usr/bin/env bash
# Build, test, stage and activate one revision. The VPS keeps its application credentials.
set -euo pipefail
cd "$(dirname "$0")/.."

revision=${DEPLOY_REVISION:-$(git rev-parse HEAD)}
platform=${DEPLOY_PLATFORM:-linux/amd64}
attempt=${DEPLOY_ATTEMPT:-$(date -u +%Y%m%d%H%M%S)-$$}
[[ "$revision" =~ ^[a-f0-9]{40}$ && "$attempt" =~ ^[0-9]+(-[0-9]+)*$ && "${#attempt}" -le 40 ]] ||
  { echo "Invalid release revision or attempt." >&2; exit 1; }
tag="$revision-$attempt"

remote() {
  : "${DEPLOY_HOST:?Set DEPLOY_HOST to the VPS SSH login.}"
  local options=(-p "${DEPLOY_PORT:-22}" -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15)
  if [[ -n "${DEPLOY_IDENTITY:-}" ]]; then
    options+=(-i "$DEPLOY_IDENTITY" -o IdentitiesOnly=yes)
  fi
  ssh "${options[@]}" -- "$DEPLOY_HOST" "/opt/pamoq/bin/ci-release-ssh $*"
}

build() {
  docker buildx build --platform "$platform" -t "pamoq-api:$tag" --load apps/api
  docker buildx build --platform "$platform" -t "pamoq-web:$tag" --load \
    -f apps/web/Dockerfile.prod --build-arg NEXT_PUBLIC_SITE_URL=https://pamoq.com apps/web
}

stage() {
  tar -cf - docker-compose.prod.yml docker-compose.vps.yml infra/caddy/Caddyfile infra/postgres/init.sh \
    scripts/activate-release.sh scripts/activate-live-release.sh scripts/retire-live-slot.sh |
    remote stage "$tag"
  docker save "pamoq-api:$tag" "pamoq-web:$tag" | gzip -1 | remote load "$tag"
}

case "${1:-all}" in
  build) build ;;
  smoke) bash scripts/smoke-release.sh "$tag" ;;
  check) remote check ;;
  stage) stage ;;
  activate) remote activate "$tag" ;;
  all)
    build
    bash scripts/smoke-release.sh "$tag"
    remote check
    stage
    remote activate "$tag"
    ;;
  *) echo "Expected build, smoke, check, stage, activate or all." >&2; exit 2 ;;
esac
