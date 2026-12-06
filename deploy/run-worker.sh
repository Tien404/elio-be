#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

case ${1:-} in
    --process-quizzes|--cleanup-staging) ;;
    *) echo "Specify --process-quizzes or --cleanup-staging." >&2; exit 2 ;;
esac
[[ $# == 1 ]]
lock_operations -sn || exit 0
exec 8>".${1#--}.lock"
flock -xn 8 || exit 0
load_release "$current_release"
container="elio-${1#--}-job"
# Use a named container so a timed-out Docker client cannot leave a job running.
trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT
timeout --kill-after=10s 180s docker compose --env-file .env -f docker-compose.prod.yml \
    run --name "$container" --rm --no-deps -T worker python -m app.worker "$1"
