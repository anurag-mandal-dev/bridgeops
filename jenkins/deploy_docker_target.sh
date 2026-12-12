#!/usr/bin/env bash
set -euo pipefail

: "${DEPLOY_HOST:?DEPLOY_HOST must be set by Jenkins}"
: "${DEPLOY_USER:?DEPLOY_USER must be set by Jenkins}"
: "${IMAGE_TAG:?IMAGE_TAG must be set by BridgeOps}"
: "${DEPLOY_ENV:?DEPLOY_ENV must be set by Jenkins}"
: "${DEPLOY_SSH_KEY:?DEPLOY_SSH_KEY must be set by Jenkins}"
: "${DEPLOY_PORT:=80}"
: "${DEPLOY_SSH_PORT:=22}"

if [[ ! "$DEPLOY_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]; then
  echo "DEPLOY_HOST contains unsupported characters." >&2
  exit 2
fi
if [[ ! "$DEPLOY_USER" =~ ^[a-z_][a-z0-9_-]*$ ]]; then
  echo "DEPLOY_USER contains unsupported characters." >&2
  exit 2
fi
if [[ ! "$IMAGE_TAG" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]]; then
  echo "IMAGE_TAG contains unsupported characters." >&2
  exit 2
fi
if [[ ! "$DEPLOY_ENV" =~ ^[A-Za-z0-9_-]{1,32}$ ]]; then
  echo "DEPLOY_ENV contains unsupported characters." >&2
  exit 2
fi
if [[ ! "$DEPLOY_PORT" =~ ^[0-9]{1,5}$ ]] || (( DEPLOY_PORT < 1 || DEPLOY_PORT > 65535 )); then
  echo "DEPLOY_PORT must be between 1 and 65535." >&2
  exit 2
fi
if [[ ! "$DEPLOY_SSH_PORT" =~ ^[0-9]{1,5}$ ]] || (( DEPLOY_SSH_PORT < 1 || DEPLOY_SSH_PORT > 65535 )); then
  echo "DEPLOY_SSH_PORT must be between 1 and 65535." >&2
  exit 2
fi

target="${DEPLOY_USER}@${DEPLOY_HOST}"
image="bridgeops-sample:${IMAGE_TAG}"
archive_name="bridgeops-image-${IMAGE_TAG}.tar.gz"
remote_archive="/tmp/${archive_name}"
remote_script="/tmp/bridgeops-deploy-${IMAGE_TAG}.sh"
temporary_directory="$(mktemp -d)"
trap 'rm -rf "$temporary_directory"' EXIT

ssh_opts=(
  -i "$DEPLOY_SSH_KEY"
  -o BatchMode=yes
  -o StrictHostKeyChecking=accept-new
  -o UserKnownHostsFile=/dev/null
)

docker save "$image" | gzip > "${temporary_directory}/${archive_name}"
scp -P "$DEPLOY_SSH_PORT" "${ssh_opts[@]}" \
  "${temporary_directory}/${archive_name}" "${target}:${remote_archive}"
scp -P "$DEPLOY_SSH_PORT" "${ssh_opts[@]}" \
  jenkins/remote_deploy.sh "${target}:${remote_script}"
ssh -p "$DEPLOY_SSH_PORT" "${ssh_opts[@]}" -o ConnectTimeout=10 \
  "$target" "bash '${remote_script}' '${remote_archive}' '${IMAGE_TAG}' '${DEPLOY_PORT}' '${DEPLOY_ENV}'"

health_host="${DEPLOY_HEALTH_HOST:-$DEPLOY_HOST}"
for attempt in $(seq 1 20); do
  if curl --fail --silent --connect-timeout 2 --max-time 5 \
    "http://${health_host}:${DEPLOY_PORT}/health"; then
    exit 0
  fi
  sleep 2
done

echo "Deployment health check failed after bounded retries." >&2
exit 1