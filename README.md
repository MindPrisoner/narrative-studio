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

安装 Docker、Docker Compose v2 和 OpenSSL。在 Linux、macOS 的 Bash 或 WSL 中进入项目目录，执行

```bash
bash scripts/install.sh
```

脚本会生成独立的配置和随机密钥，构建并启动服务。默认打开 http://127.0.0.1:18080/，选择“初次设置管理员”，输入安装时显示的初始化令牌并创建账户。非交互执行时，请从受保护的 `.env` 读取 `STUDIO_SETUP_TOKEN`。管理员登录后，可在作品列表或工作台打开“模型配置”，进入向导，填写、测试并保存聊天和向量服务。未配置模型也可以使用编辑功能。

端口或项目名已被占用时，可指定独立名称和端口

```bash
bash scripts/install.sh --project my-narrative-public --port 18081
```

脚本不会覆盖已有部署。已有实例升级请先阅读 [部署、备份与恢复](docs/deployment.md)。本地 HTTP 使用非 Secure Cookie，正式部署需要 HTTPS。创建作品后，可以新建章节，或导入 [原创示例文稿](examples/harbor-sample.md)。

更多下载、账户设置、创作与故障处理步骤见 [从安装到开始创作](docs/getting-started.md)。Windows 用户可通过 WSL 使用安装脚本。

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
