# 部署与恢复

## 首次安装

安装 Docker、Docker Compose v2 和 OpenSSL。进入公开版项目目录执行

```bash
bash scripts/install.sh
```

脚本默认使用 Compose 项目 `narrative-studio-public`，将应用绑定在本机 `127.0.0.1:18080`。可用 `--project 名称 --port 端口` 指定其他名称和端口。首次构建需要访问镜像和依赖软件源。脚本将密码、加密密钥和管理员初始化令牌写入权限为 600 的 `.env`。请保留该文件并限制访问。

打开脚本显示的地址，选择“初次设置管理员”，输入初始化令牌并创建账户。初始化完成后入口自动隐藏。管理员可在作品列表或工作台进入“模型配置向导”。聊天和向量服务均为可选，配置步骤与外发说明见 [模型配置](ai.md)。

查看或停止默认部署可执行

```bash
docker compose --env-file .env -p narrative-studio-public ps
docker compose --env-file .env -p narrative-studio-public stop
```

使用自定义项目名时请相应替换。安装脚本检测到同名容器或数据卷时会停止，避免覆盖已有实例。启动失败时脚本保留已创建的数据和配置。先检查 `ps` 和日志，确认项目名及端口后，再使用同一项目名执行 `up -d --build --wait`。

## 已有部署升级

升级前备份数据库、原镜像和 `.env`，确认恢复可用。保留与数据卷匹配的 `STUDIO_DB_PASSWORD` 和 `STUDIO_RUNTIME_PASSWORD`。不要对已有数据卷执行 `down -v`。升级时继续使用原 Compose 项目名，避免连接到新卷。

网页配置需要 `STUDIO_SETTINGS_KEY` 和 `STUDIO_SETUP_TOKEN`。尚未使用网页配置的旧实例可以在公开版目录执行

```bash
bash scripts/install.sh --prepare
```

该命令仅为现有 `.env` 补充缺失的密钥，不启动或重建服务。若实例曾保存网页配置，必须恢复原来的 `STUDIO_SETTINGS_KEY`。丢失该密钥将无法解密已保存的配置。请先确认 `STUDIO_IMAGE` 使用该实例专用的镜像名，避免覆盖其他实例的镜像。随后按原部署使用的 Compose 项目名和配置文件重建服务。迁移账户需要创建 pgcrypto 扩展的权限。

升级后用令牌初始化管理员。也可以输入已有账户的正确密码，将该账户设为管理员。首次保存网页配置前，原有模型环境变量继续生效。保存后数据库中的配置优先生效。

## 网络与模型

本地 HTTP 安装使用 `STUDIO_SECURE_COOKIE=0`。正式部署应通过 HTTPS 反向代理访问，启用 Secure Cookie，并为 SSE 关闭代理缓冲。配置入口限流、注册控制、日志脱敏、模型预算及备份。当前应用提供开放注册，部署者需要在入口限制访问。不要把数据库端口公开。

可选的 CPU 向量服务需要部署者自行准备模型文件，镜像构建及推理需要额外的磁盘和内存。模型目录与权重须遵循模型的许可证。具体设置见 [模型配置](ai.md)。

## 备份

以下命令以快速启动的项目名为例。使用其他项目名时相应调整。备份包含私有文稿，应加密并限制访问。

```bash
export COMPOSE_PROJECT_NAME=narrative-studio-public
./scripts/backup.sh /path/to/protected/backups
./scripts/restore-check.sh /path/to/protected/backups/实际备份文件.dump
```

恢复检查会创建并保留一个独立验证库，输出记录数和库名。核对结果后由管理员按保留策略清理该验证库。正式恢复前应暂停写入，备份当前数据并确认应用和迁移版本兼容。升级前保留旧镜像、配置和经过恢复验证的备份。避免对已有卷执行 `down -v`。

## 本地开发

需要 Python 3.12、uv、Node.js 22.12 以上、PostgreSQL 16 和 pgvector。先创建独立数据库，迁移账户需要安装 vector、pg_trgm 和 pgcrypto 扩展的权限。开发命令见 [测试说明](testing.md)。
