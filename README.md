# Narrative Studio

面向中文长篇小说、剧本和游戏叙事的自托管创作工作台。管理正文与世界设定，追踪人物、事件和伏笔。无需配置模型即可使用核心编辑功能。

![文稿工作台预览](docs/workspace-preview.png)

*界面预览使用原创示例和模拟接口。*

## 功能

- 作品、分卷、章节和富文本编辑，支持自动保存、版本历史、恢复与本地草稿
- 人物、地点、事件、关系、双时间线、伏笔和场景管理
- Markdown、DOCX 文稿导入导出，以及剧本和分镜工作流
- 作者可向已有账户授权只读访问
- 可选创作助手提供来源预览、审稿提案和人工批准
- 可选语义检索和按作品授权的后台增量索引

## 快速启动

需要 Docker 和 Docker Compose v2。以下命令适用于 Linux、macOS 的 Bash 或 WSL。在项目根目录首次执行，已有 `.env` 时请保留原配置。

```bash
umask 077
(
  set -C
  {
    printf 'STUDIO_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)"
    printf 'STUDIO_RUNTIME_PASSWORD=%s\n' "$(openssl rand -hex 32)"
    printf 'STUDIO_PORT=18080\nSTUDIO_SECURE_COOKIE=0\n'
  } > .env
)
docker compose -p narrative-studio-demo config --quiet
docker compose -p narrative-studio-demo up -d --build --wait
curl -fsS http://127.0.0.1:18080/api/health
```

打开 http://127.0.0.1:18080/ 注册账户。创建作品后，可以新建章节，或导入 [原创示例文稿](examples/harbor-sample.md)。

本地 HTTP 使用 `STUDIO_SECURE_COOKIE=0`。正式部署应使用 HTTPS 和 Secure Cookie。启动前检查端口和 Compose 项目名，避免与已有实例冲突。停止服务可运行 `docker compose -p narrative-studio-demo stop`。

## 文档

- [架构与需求](docs/architecture.md)
- [接口](docs/contract.md) · [数据库](docs/database.md)
- [模型配置与数据传输](docs/ai.md)
- [部署、备份与恢复](docs/deployment.md)
- [开发与测试](docs/testing.md)
- [贡献指南](CONTRIBUTING.md) · [安全报告](SECURITY.md)

## 隐私与限制

模型调用默认关闭。配置模型后，作者需要确认外发范围。向量索引可单独启用，可能发送作品片段并产生服务费用。浏览器本地草稿未加密，请在共享设备上谨慎使用。

当前默认支持开放注册，适合受控网络内的自托管使用。面向公网时请先配置 HTTPS、注册和访问控制、限流、模型费用上限及备份策略。大规模并发和超长作品仍需进一步验证。

## 许可证

项目源码采用 [Apache License 2.0](LICENSE)。第三方依赖及模型分别遵循其各自的许可证。见 [第三方许可说明](THIRD_PARTY.md)。
