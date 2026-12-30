#!/usr/bin/env bash
set -euo pipefail
backup=${1:?请指定备份文件}
database="verify_$(date -u +%Y%m%d%H%M%S)_$$"
docker compose exec -T db createdb -U narrative "$database"
docker compose exec -T db pg_restore -U narrative -d "$database" --exit-on-error --single-transaction < "$backup"
docker compose exec -T db psql -U narrative -d "$database" -v ON_ERROR_STOP=1 -c \
  'SELECT (SELECT count(*) FROM works) AS works, (SELECT count(*) FROM chapters) AS chapters, (SELECT count(*) FROM chapter_versions) AS versions, (SELECT version_num FROM alembic_version) AS migration'
printf '恢复库 %s\n' "$database"
