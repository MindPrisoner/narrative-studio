#!/usr/bin/env bash
set -euo pipefail
umask 077

usage() {
  cat <<'HELP'
用法
  bash scripts/install.sh [--project 名称] [--port 端口]
  bash scripts/install.sh --prepare

首次安装需要 Docker、Docker Compose v2 和 OpenSSL。
--prepare 仅为已有 .env 补充网页配置所需的密钥，不启动或更新服务。
HELP
}
project=narrative-studio-public
port=18080
port_given=0
prepare=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --project) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; project="$2"; shift 2 ;;
    --port) [[ $# -ge 2 ]] || { usage >&2; exit 2; }; port="$2"; port_given=1; shift 2 ;;
    --prepare) prepare=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
[[ "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo '项目名格式无效。' >&2; exit 2; }
[[ "$port" =~ ^[0-9]{1,5}$ ]] && (( 10#$port >= 1 && 10#$port <= 65535 )) || {
  echo '端口必须在 1 到 65535 之间。' >&2; exit 2;
}
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
[[ -f compose.yaml && -f backend/app/admin.py ]] || { echo '请在公开版项目中运行。' >&2; exit 1; }
command -v openssl >/dev/null || { echo '请先安装 OpenSSL。' >&2; exit 1; }
[[ ! -L .env ]] || { echo '为保护现有配置，不修改符号链接 .env。' >&2; exit 1; }
if (( prepare )); then
  [[ -f .env ]] || { echo '--prepare 需要已有的 .env。' >&2; exit 1; }
else
  command -v docker >/dev/null && docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1 || {
    echo '请先启动 Docker 并安装 Docker Compose v2。' >&2; exit 1;
  }
  if [[ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$project")" || \
        -n "$(docker volume ls -q --filter "label=com.docker.compose.project=$project")" ]] || \
        docker volume inspect "${project}_data" >/dev/null 2>&1; then
    echo "项目 $project 已有容器或数据卷，未改动。请先核对已有部署和备份。" >&2
    echo "已有部署可用 --prepare 补充配置密钥。" >&2
    exit 1
  fi
  if (( port_given )) && [[ -f .env ]] && grep -Eq '^STUDIO_PORT=[^[:space:]]+' .env; then
    echo '已有 .env 的端口设置。请先修改 STUDIO_PORT，脚本不会覆盖。' >&2; exit 1
  fi
fi
keys=(STUDIO_SETTINGS_KEY STUDIO_SETUP_TOKEN)
if (( ! prepare )); then
  keys+=(STUDIO_DB_PASSWORD STUDIO_RUNTIME_PASSWORD STUDIO_IMAGE STUDIO_PORT STUDIO_SECURE_COOKIE
    STUDIO_LLM_BASE_URL STUDIO_LLM_MODEL STUDIO_LLM_API_KEY STUDIO_LLM_MAX_TOKENS
    STUDIO_LLM_STREAM_USAGE STUDIO_AI_CONCURRENCY STUDIO_EMBEDDING_BASE_URL STUDIO_EMBEDDING_MODEL
    STUDIO_EMBEDDING_REVISION STUDIO_EMBEDDING_API_KEY)
fi
for key in "${keys[@]}"; do
  if printenv "$key" >/dev/null 2>&1; then
    echo "当前环境已设置 $key。请先取消该变量，避免与 .env 混用。" >&2; exit 1
  fi
done

tmp="$(mktemp ./.env.install.XXXXXX)"
trap 'rm -f -- "$tmp" "$tmp.next"' EXIT
if [[ -f .env ]]; then
  cp -- .env "$tmp"
  chmod 600 "$tmp"
fi
written=0
ensure_value() {
  local key="$1" value="$2" count
  written=0
  count="$(grep -Ec "^[[:space:]]*(export[[:space:]]+)?${key}=" "$tmp" || true)"
  (( count <= 1 )) || { echo "配置中有重复的 $key，请先手动整理。" >&2; exit 1; }
  if (( count == 0 )); then
    printf '\n%s=%s\n' "$key" "$value" >> "$tmp"
    written=1
  elif grep -Eq "^[[:space:]]*(export[[:space:]]+)?${key}=[[:space:]]*$" "$tmp"; then
    STUDIO_INSTALL_VALUE="$value" awk -v key="$key" '
      $0 ~ "^[[:space:]]*(export[[:space:]]+)?" key "=" { print key "=" ENVIRON["STUDIO_INSTALL_VALUE"]; next }
      { print }
    ' "$tmp" > "$tmp.next"
    mv -- "$tmp.next" "$tmp"
    written=1
  fi
}
if (( ! prepare )); then
  ensure_value STUDIO_DB_PASSWORD "$(openssl rand -hex 32)"
  ensure_value STUDIO_RUNTIME_PASSWORD "$(openssl rand -hex 32)"
  ensure_value STUDIO_PORT "$port"
  ensure_value STUDIO_IMAGE "${project}-web:local"
  ensure_value STUDIO_SECURE_COOKIE 0
fi
ensure_value STUDIO_SETTINGS_KEY "$(openssl rand -hex 32)"
setup="$(openssl rand -hex 32)"
ensure_value STUDIO_SETUP_TOKEN "$setup"
setup_written="$written"
for key in STUDIO_SETTINGS_KEY STUDIO_SETUP_TOKEN; do
  if ! grep -Eq "^[[:space:]]*(export[[:space:]]+)?${key}=[0-9a-fA-F]{64}[[:space:]]*$" "$tmp"; then
    echo "$key 必须是未加引号的 64 位十六进制值。配置未改动。" >&2; exit 1
  fi
done
if (( ! prepare )); then
  if ! grep -Eq "^[[:space:]]*(export[[:space:]]+)?STUDIO_IMAGE=${project}-web:local[[:space:]]*$" "$tmp"; then
    echo "请先将 .env 的 STUDIO_IMAGE 设为 ${project}-web:local，避免覆盖其他镜像。配置未改动。" >&2; exit 1
  fi
  if ! grep -Eq '^[[:space:]]*(export[[:space:]]+)?STUDIO_SECURE_COOKIE=0[[:space:]]*$' "$tmp"; then
    echo '本地 HTTP 安装需要在 .env 设置 STUDIO_SECURE_COOKIE=0。配置未改动。' >&2; exit 1
  fi
fi
chmod 600 "$tmp"
mv -- "$tmp" .env
trap - EXIT
if (( setup_written )); then
  if [[ -t 1 ]]; then
    printf '管理员初始化令牌，请妥善保存并用于网页首次设置\n%s\n' "$setup"
  else
    echo '初始化令牌已写入 .env 的 STUDIO_SETUP_TOKEN，请通过安全方式读取。'
  fi
else
  echo '已保留 .env 中的初始化令牌。'
fi
unset setup
if (( prepare )); then
  echo '配置密钥已准备。请先备份，再按原部署项目名重新创建 Web 服务。'
  exit 0
fi
compose=(docker compose -f "$root/compose.yaml" --env-file .env -p "$project")
"${compose[@]}" config --quiet
if ! "${compose[@]}" config --images | grep -Fxq "${project}-web:local"; then
  echo "为避免覆盖其他镜像，请将 .env 的 STUDIO_IMAGE 设为 ${project}-web:local 后重试。" >&2
  exit 1
fi
if ! "${compose[@]}" up -d --build --wait; then
  echo "部署未完成。已保留创建的数据和配置，请检查 docker compose -p $project ps。" >&2
  echo "排除问题后可执行 docker compose --env-file .env -p $project up -d --build --wait。" >&2
  exit 1
fi
address="$("${compose[@]}" port web 8000)"
printf '部署完成，请打开 http://%s/ 并选择初次设置管理员。\n' "$address"
printf '停止服务可执行 docker compose --env-file .env -p %s stop。\n' "$project"
