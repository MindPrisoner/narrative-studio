# 部署与恢复

## Compose

安装 Docker、Docker Compose v2 和 OpenSSL。使用独立目录及独立的 Compose 项目名。首次启动见 [快速启动](../README.md#快速启动)。数据库卷与应用配置应由部署者单独管理。

`STUDIO_DB_PASSWORD` 用于数据库初始化和迁移，`STUDIO_RUNTIME_PASSWORD` 用于应用运行账户。仅在首次创建空卷时生成密码。已有数据库卷必须保留匹配的配置。应用默认仅绑定回环地址。可通过 `STUDIO_PORT` 调整端口。

正式部署应通过 HTTPS 反向代理访问，保留 Secure Cookie，并为 SSE 关闭代理缓冲。配置入口限流、注册控制、日志脱敏、模型预算及备份。当前应用提供开放注册，部署者需要在入口限制访问。不要把数据库端口公开。

## 模型

模型默认不配置。按 [模型文档](ai.md) 设置聊天和向量服务。可选的 CPU 向量服务需要部署者自行准备模型文件，镜像构建及推理需要额外的磁盘和内存。模型目录与权重须遵循模型的许可证。

## 备份

以下命令以快速启动的项目名为例。使用其他项目名时相应调整。备份包含私有文稿，应加密并限制访问。

```bash
export COMPOSE_PROJECT_NAME=narrative-studio-demo
./scripts/backup.sh /path/to/protected/backups
./scripts/restore-check.sh /path/to/protected/backups/实际备份文件.dump
```

恢复检查会创建并保留一个独立验证库，输出记录数和库名。核对结果后由管理员按保留策略清理该验证库。正式恢复前应暂停写入，备份当前数据并确认应用和迁移版本兼容。升级前保留旧镜像、配置和经过恢复验证的备份。避免对已有卷执行 `down -v`。

## 本地开发

需要 Python 3.12、uv、Node.js 22.12 以上、PostgreSQL 16 和 pgvector。先创建独立数据库，迁移账户需要安装 vector 和 pg_trgm 扩展的权限。开发命令见 [测试说明](testing.md)。
