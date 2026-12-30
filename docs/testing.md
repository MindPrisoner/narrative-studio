# 开发与测试

需要 Python 3.12、uv、Node.js 22.12 以上、PostgreSQL 16 和 pgvector。使用独立测试数据库，库名必须以 `_test` 结尾。测试会写入随机账户和样本数据。

## 前端

```bash
cd frontend
npm ci
npm run build
```

## 后端

以下示例使用本机 PostgreSQL 的默认连接方式。按本机配置调整连接地址。

```bash
cd backend
uv sync --frozen --no-install-project
export STUDIO_TEST_DATABASE_URL='postgresql+psycopg:///narrative_test'
export STUDIO_DATABASE_URL="$STUDIO_TEST_DATABASE_URL"
uv run --no-sync alembic upgrade head
uv run --no-sync pytest -q
uv run --no-sync ruff check app tests alembic
uv run --no-sync ruff format --check app tests alembic
```

真实向量服务测试默认跳过。只有显式设置 `STUDIO_LIVE_EMBEDDING_URL` 才会请求该服务。

安装脚本的安全检查可在项目根目录执行 `bash tests/install.test.sh`。测试使用临时目录和 Docker 替身，不启动容器。

## 浏览器

先构建前端，按上节迁移独立测试库。启动测试服务时设置 `STUDIO_DATABASE_URL` 和 `STUDIO_SECURE_COOKIE=0`。默认访问 `http://127.0.0.1:8000`，可用 `STUDIO_TEST_URL` 覆盖。模型相关测试需要本地替身。

```bash
# 在 backend 目录启动本地模型替身
uv run --no-sync uvicorn mock_model:app --app-dir tests --host 127.0.0.1 --port 9999
```

在另一终端启动后端。确保连接的是独立测试库。

```bash
cd backend
export STUDIO_DATABASE_URL='postgresql+psycopg:///narrative_test'
export STUDIO_SECURE_COOKIE=0
export STUDIO_LLM_BASE_URL='http://127.0.0.1:9999/v1'
export STUDIO_LLM_MODEL='test'
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在第三个终端运行浏览器测试。

```bash
cd tests
npm ci
npx playwright install chromium
STUDIO_TEST_MODEL=1 npm test -- --workers=1
```

已有 Chromium 可通过 `STUDIO_CHROME` 指定可执行文件。GitHub Actions 会使用独立 PostgreSQL 服务运行迁移、后端、前端和浏览器测试。

管理员初始化与网页配置测试需要独立的空白工作室。在测试服务设置 `STUDIO_SETUP_TOKEN` 和 `STUDIO_SETTINGS_KEY`，并在运行 `settings.spec.js` 时设置同值的 `STUDIO_TEST_SETUP_TOKEN`。该测试会创建管理员并保存测试配置，请勿连接已有实例。
