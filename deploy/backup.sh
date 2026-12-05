#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

lock_operations -x
load_release "$current_release"
command -v azcopy >/dev/null
backup_root=${ELIO_BACKUP_ROOT:-/var/backups/elio}
destination=${ELIO_BACKUP_DESTINATION:-https://eliobackup31024.blob.core.windows.net/elio-backups}
bundle=$(mktemp -d "$backup_root/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")
paused=false
pdf_paused=false

resume() {
    if [[ $paused == true ]]; then
        compose start api
    fi
    if [[ $pdf_paused == true ]]; then
        start_pdf_worker
    fi
}
trap resume EXIT

# The shared lock waits for current timer jobs and keeps new jobs and migrations out.
[[ -n $(compose ps --status running -q api) ]]
paused=true
started=$(date +%s)
if pdf_worker_running; then
    pdf_paused=true
    stop_pdf_worker
fi
compose stop --timeout 60 api
cut_at=$(date -u +%FT%TZ)
compose exec -T db sh -ec '
    export MYSQL_PWD=$MYSQL_PASSWORD
    exec mysqldump --single-transaction --no-tablespaces --set-gtid-purged=OFF \
        -u "$MYSQL_USER" "$MYSQL_DATABASE"
' > "$bundle/database.sql"
compose run --rm --no-deps -T worker     tar -C /var/lib/elio/private -cf - . > "$bundle/uploads.tar"
cp -- "$current_release" "$bundle/release.txt"
printf 'cut_at=%s\n' "$cut_at" >> "$bundle/release.txt"
compose exec -T db sh -ec '
    export MYSQL_PWD=$MYSQL_PASSWORD
    exec mysql -u "$MYSQL_USER" "$MYSQL_DATABASE" -Nse "SELECT migration_id FROM schema_migrations ORDER BY migration_id"
' >> "$bundle/release.txt"
(
    cd -- "$bundle"
    sha256sum database.sql uploads.tar release.txt > SHA256SUMS
)
resume
paused=false
pdf_paused=false
echo "Backup cut completed in $(( $(date +%s) - started )) seconds."
flock -u 9
AZCOPY_AUTO_LOGIN_TYPE=MSI azcopy copy "$bundle" "$destination/" --recursive=true
echo "Backup uploaded: $(basename -- "$bundle")"
