#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
mkdir -p "$temporary/project/scripts" "$temporary/project/backend/app" "$temporary/bin"
cp "$root/scripts/install.sh" "$temporary/project/scripts/install.sh"
cp "$root/compose.yaml" "$temporary/project/compose.yaml"
touch "$temporary/project/backend/app/admin.py"
cat > "$temporary/bin/docker" <<'DOCKER'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >> "$DOCKER_CALLS"
case "$1" in
  ps) if [[ "${FAKE_EXISTING:-0}" == 1 ]]; then echo existing-container; fi ;;
  volume) exit 1 ;;
  info) exit 0 ;;
  compose)
    case "$*" in
      *"config --images"*) sed -n 's/^STUDIO_IMAGE=//p' .env ;;
      *"port web 8000"*) echo '127.0.0.1:18081' ;;
    esac ;;
  *) exit 1 ;;
esac
DOCKER
chmod +x "$temporary/bin/docker"
export PATH="$temporary/bin:$PATH" DOCKER_CALLS="$temporary/calls"
unset STUDIO_DB_PASSWORD STUDIO_RUNTIME_PASSWORD STUDIO_SETTINGS_KEY STUDIO_SETUP_TOKEN \
  STUDIO_IMAGE STUDIO_PORT STUDIO_SECURE_COOKIE STUDIO_LLM_BASE_URL STUDIO_LLM_MODEL \
  STUDIO_LLM_API_KEY STUDIO_LLM_MAX_TOKENS STUDIO_LLM_STREAM_USAGE STUDIO_AI_CONCURRENCY \
  STUDIO_EMBEDDING_BASE_URL STUDIO_EMBEDDING_MODEL STUDIO_EMBEDDING_REVISION STUDIO_EMBEDDING_API_KEY
cd "$temporary/project"
bash scripts/install.sh --project public-test --port 18081 > "$temporary/output"
grep -Eq '^STUDIO_SETTINGS_KEY=[0-9a-f]{64}$' .env
grep -Eq '^STUDIO_SETUP_TOKEN=[0-9a-f]{64}$' .env
grep -q '^STUDIO_IMAGE=public-test-web:local$' .env
grep -q '^STUDIO_PORT=18081$' .env
grep -q '^STUDIO_SECURE_COOKIE=0$' .env
grep -q 'up -d --build --wait' "$DOCKER_CALLS"
grep -q 'http://127.0.0.1:18081/' "$temporary/output"
cp .env "$temporary/original"
bash scripts/install.sh --prepare > /dev/null
cmp .env "$temporary/original"
if FAKE_EXISTING=1 bash scripts/install.sh --project public-test > /dev/null 2>&1; then
  echo 'Existing deployment should be protected' >&2; exit 1
fi
cmp .env "$temporary/original"
sed -i 's/^STUDIO_SETTINGS_KEY=.*/STUDIO_SETTINGS_KEY=invalid/' .env
cp .env "$temporary/invalid"
if bash scripts/install.sh --prepare > /dev/null 2>&1; then
  echo 'Invalid encryption key should be rejected' >&2; exit 1
fi
cmp .env "$temporary/invalid"
echo 'Installer checks passed'
