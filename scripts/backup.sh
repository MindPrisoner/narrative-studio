#!/usr/bin/env bash
set -euo pipefail
umask 077
destination=${1:?请指定备份目录}
mkdir -p "$destination"
backup=$(mktemp "$destination/narrative-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX.dump")
trap 'rm -f -- "$backup"' EXIT
docker compose exec -T db pg_dump -U narrative -Fc narrative > "$backup"
docker compose exec -T db pg_restore --list < "$backup" > /dev/null
trap - EXIT
printf '%s\n' "$backup"
