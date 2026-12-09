#!/usr/bin/env bash
# Installed on the VPS as the forced command for the GitHub Actions key.
set -euo pipefail
umask 077
root=/opt/pamoq
runner="$root/bin/ci-release-ssh"

if [[ -n "${SSH_ORIGINAL_COMMAND:-}" ]]; then
  read -r -a request <<< "$SSH_ORIGINAL_COMMAND"
  [[ "${request[0]:-}" == "$runner" ]] || { echo "Unsupported SSH command." >&2; exit 1; }
  set -- "${request[@]:1}"
fi

if [[ "$#" == 1 && "$1" == check ]]; then
  test -r "$root/.env.prod"
  test -d "$root/releases"
  docker info --format 'Docker {{.ServerVersion}} on {{.Architecture}}'
  exit 0
fi
[[ "$#" == 2 && "$2" =~ ^[a-f0-9]{40}-[0-9]+(-[0-9]+)*$ ]] || { echo "Invalid release command." >&2; exit 1; }
tag=$2
release="$root/releases/$tag"
case "$1" in
  stage)
    mkdir -m 700 -- "$release"
    tar --no-overwrite-dir -xf - -C "$release" \
      docker-compose.prod.yml docker-compose.vps.yml infra/caddy/Caddyfile infra/postgres/init.sh \
      scripts/activate-release.sh scripts/activate-live-release.sh scripts/retire-live-slot.sh
    printf 'PAMOQ_API_IMAGE=pamoq-api:%s\nPAMOQ_WEB_IMAGE=pamoq-web:%s\n' "$tag" "$tag" > "$release/images.env"
    ;;
  load)
    test -r "$release/images.env"
    docker load
    docker image inspect "pamoq-api:$tag" "pamoq-web:$tag" >/dev/null
    ;;
  activate)
    test -r "$release/images.env"
    docker image inspect "pamoq-api:$tag" "pamoq-web:$tag" >/dev/null
    exec bash "$release/scripts/activate-release.sh" "$release"
    ;;
  *) echo "Unsupported release command." >&2; exit 1 ;;
esac
