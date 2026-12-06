#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 2 ]]; then
    echo "Usage: restore.sh DOWNLOADED_BACKUP_DIR NEW_RESTORE_DIR" >&2
    exit 2
fi
bundle=$(realpath -- "$1")
target=$2
(
    cd -- "$bundle"
    sha256sum database.sql uploads.tar release.txt | cmp - SHA256SUMS
)
mkdir -m 700 -- "$target"
target=$(realpath -- "$target")
mkdir -m 700 -- "$target/private"
python3 - "$bundle/uploads.tar" "$target/private" <<'PY'
import sys
import tarfile

with tarfile.open(sys.argv[1], "r:") as archive:
    for member in archive:
        if not (member.isfile() or member.isdir()):
            raise SystemExit(f"Unexpected entry type in backup: {member.name}")
        archive.extract(member, sys.argv[2], filter="data")
PY

container="elio-restore-$(openssl rand -hex 8)"
{
    echo "MYSQL_DATABASE=elio_restore"
    printf 'MYSQL_ROOT_PASSWORD=%s\n' "$(openssl rand -hex 24)"
} > "$target/mysql.env"
docker volume create "$container" >/dev/null
docker run -d --name "$container" --network none --env-file "$target/mysql.env" \
    --mount "type=volume,source=$container,target=/var/lib/mysql" mysql:8.4 >/dev/null
printf '%s\n' "$container" > "$target/mysql-container"
for ((attempt = 0; attempt < 90; attempt++)); do
    if docker exec "$container" sh -ec '
        MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -h 127.0.0.1 -u root elio_restore -Nse "SELECT 1"
    ' >/dev/null 2>&1; then
        docker exec -i "$container" sh -ec '
            MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -u root elio_restore
        ' < "$bundle/database.sql"
        echo "Restored into isolated container $container, schema elio_restore, and $target/private"
        exit
    fi
    sleep 2
done
echo "Restore MySQL did not become ready; inspect $container." >&2
exit 1
