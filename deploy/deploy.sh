#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

validate_image() {
    [[ $1 =~ ^ghcr\.io/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$ && $2 =~ ^[a-f0-9]{40}$ ]]
}

smoke() {
    local base=https://eliolms.me
    curl -fsS --retry 8 --retry-all-errors --retry-delay 5 --max-time 15 "$base/health/live" >/dev/null &&
        curl -fsS --max-time 15 "$base/health/ready" >/dev/null &&
        [[ $(curl -fsS --max-time 15 "$base/health/version" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])') == "$ELIO_BACKEND_SHA" ]] &&
        [[ $(curl -fsS --max-time 15 "$base/frontend-version.txt") == "$ELIO_FRONTEND_SHA" ]] &&
        curl -fsS --max-time 15 "$base/login" >/dev/null
}

start_release() {
    compose up -d --wait --wait-timeout 90 api web && smoke || return 1
    if compose config --services | grep -Fxq pdf-worker; then
        compose --profile pdf-import up -d --wait --wait-timeout 30 pdf-worker
    fi
}

lock_operations -x
case ${1:-} in
    bootstrap)
        [[ $# == 5 && ! -f $current_release ]]
        validate_image "$2" "$3"
        validate_image "$4" "$5"
        use_release "$2" "$3" "$4" "$5"
        ;;
    frontend|backend)
        [[ $# == 3 ]]
        validate_image "$2" "$3"
        load_release "$current_release"
        if [[ $1 == frontend ]]; then
            use_release "$2" "$3" "$ELIO_BACKEND_IMAGE" "$ELIO_BACKEND_SHA"
        else
            use_release "$ELIO_FRONTEND_IMAGE" "$ELIO_FRONTEND_SHA" "$2" "$3"
        fi
        ;;
    rollback)
        [[ $# == 1 ]]
        load_release "$previous_release"
        if pdf_worker_running; then stop_pdf_worker; fi
        start_release
        save_release "$current_release"
        echo "Restored FE $ELIO_FRONTEND_SHA and BE $ELIO_BACKEND_SHA"
        exit
        ;;
    *)
        echo "Usage: deploy.sh bootstrap FE_IMAGE FE_SHA BE_IMAGE BE_SHA | frontend|backend IMAGE SHA | rollback" >&2
        exit 2
        ;;
esac

compose pull web api
compose up -d --wait --wait-timeout 150 db
pdf_was_running=false
if pdf_worker_running; then
    pdf_was_running=true
    stop_pdf_worker
fi
if ! compose run --rm --no-deps -T api python -m scripts.migrate; then
    if [[ $pdf_was_running == true ]]; then start_pdf_worker; fi
    echo "Migration failed. The running application release was left in place." >&2
    exit 1
fi
if ! start_release; then
    if pdf_worker_running; then stop_pdf_worker; fi
    if [[ -f $current_release ]]; then
        load_release "$current_release"
        start_release || echo "Rollback smoke failed; inspect the VM." >&2
    else
        compose stop api web
    fi
    echo "Release smoke failed." >&2
    exit 1
fi

if [[ -f $current_release ]]; then
    cp -- "$current_release" "$previous_release"
fi
save_release "$current_release"
echo "Deployed FE $ELIO_FRONTEND_SHA and BE $ELIO_BACKEND_SHA"
