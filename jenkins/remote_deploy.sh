#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 4 ]]; then
  echo "Usage: remote_deploy.sh ARCHIVE IMAGE_TAG HOST_PORT DEPLOY_ENV" >&2
  exit 2
fi

archive="$1"
image_tag="$2"
host_port="$3"
deployment_environment="$4"

if [[ "$archive" != /tmp/bridgeops-image-*.tar.gz ]]; then
  echo "Archive path is invalid." >&2
  exit 2
fi
if [[ ! "$image_tag" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]]; then
  echo "Image tag is invalid." >&2
  exit 2
fi
if [[ ! "$host_port" =~ ^[0-9]{1,5}$ ]] || (( host_port < 1 || host_port > 65535 )); then
  echo "Host port is invalid." >&2
  exit 2
fi
if [[ ! "$deployment_environment" =~ ^[A-Za-z0-9_-]{1,32}$ ]]; then
  echo "Deployment environment is invalid." >&2
  exit 2
fi

gzip -dc "$archive" | docker load
docker rm --force bridgeops-app >/dev/null 2>&1 || true
docker run --detach \
  --name bridgeops-app \
  --restart unless-stopped \
  --publish "${host_port}:8000" \
  --env "APP_VERSION=${image_tag}" \
  --env "DEPLOYMENT_ENV=${deployment_environment}" \
  "bridgeops-sample:${image_tag}"
rm -f -- "$archive" "$0"
