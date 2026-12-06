#!/usr/bin/env bash
# Source from an operation running with set -euo pipefail.
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
umask 077

current_release=.current-release
previous_release=.previous-release

compose() {
    docker compose --env-file .env -f docker-compose.prod.yml "$@"
}

use_release() {
    export ELIO_FRONTEND_IMAGE="$1" ELIO_FRONTEND_SHA="$2"
    export ELIO_BACKEND_IMAGE="$3" ELIO_BACKEND_SHA="$4"
}

load_release() {
    local frontend_image frontend_sha backend_image backend_sha
    {
        IFS= read -r frontend_image &&
        IFS= read -r frontend_sha &&
        IFS= read -r backend_image &&
        IFS= read -r backend_sha
    } < "$1" || return 1
    use_release "$frontend_image" "$frontend_sha" "$backend_image" "$backend_sha"
}

save_release() {
    local target=$1 temp
    temp=$(mktemp "./${target}.XXXXXX")
    printf '%s\n' "$ELIO_FRONTEND_IMAGE" "$ELIO_FRONTEND_SHA" \
        "$ELIO_BACKEND_IMAGE" "$ELIO_BACKEND_SHA" > "$temp"
    mv -f -- "$temp" "$target"
}

lock_operations() {
    exec 9>.operations.lock
    flock "$@" 9
}


pdf_worker_running() {
    [[ -n $(compose --profile pdf-import ps --status running -q pdf-worker) ]]
}

stop_pdf_worker() {
    compose --profile pdf-import stop pdf-worker
}

start_pdf_worker() {
    compose --profile pdf-import start pdf-worker
}
