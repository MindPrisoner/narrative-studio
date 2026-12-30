# 从安装到开始创作

本指南面向第一次使用 Narrative Studio 的用户。公开版通过浏览器使用，当前提供 Docker 部署方式。安装者负责运行服务和备份，作者可以直接使用浏览器。

## 1. 准备环境

在安装服务的电脑上准备 Docker、Docker Compose v2、OpenSSL 和 Bash。Docker 需要处于运行状态，并允许当前用户执行 Docker 命令。

- Windows 可使用 WSL 终端，并确保 Docker Desktop 的 WSL 集成已启用。
- macOS 可使用终端中的 Bash 和 Docker Desktop。
- Linux 可使用 Bash 和已运行的 Docker 服务。

首次构建需要联网下载镜像和依赖。Docker Desktop 的系统要求和许可条件见 [Docker 官方安装说明](https://docs.docker.com/desktop/setup/install/windows-install/)。需要其他平台的安装说明时可访问 [Docker Desktop 文档](https://docs.docker.com/desktop/setup/install/)。

## 2. 下载并启动

在 [GitHub 仓库](https://github.com/MindPrisoner/narrative-studio) 选择 Code 和 Download ZIP，解压后在终端进入解压目录。也可以使用 Git 下载

```bash
git clone https://github.com/MindPrisoner/narrative-studio.git
cd narrative-studio
```

在项目目录执行

```bash
bash scripts/install.sh
```

安装脚本会生成受保护的 `.env`，构建并启动服务。初次启动可能需要等待依赖下载。成功后打开脚本显示的地址，默认是 http://127.0.0.1:18080/ 。脚本显示管理员初始化令牌，请妥善保存。非交互运行时，令牌保存在 `.env` 的 `STUDIO_SETUP_TOKEN` 中。

如果是全新安装且默认端口已被其他程序占用，可以指定另一个端口和独立项目名

```bash
bash scripts/install.sh --project my-narrative-public --port 18081
```

已有部署时请先阅读 [部署与恢复](deployment.md)。不要删除数据卷来解决启动问题。

## 3. 设置账户

在登录页选择“初次设置管理员”，填写用户名、密码和安装时的初始化令牌。密码至少 10 个字符。创建后会自动登录。已有账户也可以通过初始化令牌和正确密码设为管理员。

其他作者可选择“注册新账户”。管理员身份用于管理工作室模型配置，不会自动获得其他作者的文稿访问权限。

## 4. 创建作品

1. 在“我的作品”中选择“新建作品”，填写名称和大纲。
2. 进入作品工作台，使用“新建章节”开始写作，也可以先创建分卷。
3. 在正文编辑器写作。编辑器支持自动保存，也可通过版本历史查看和恢复旧版本。
4. 在“世界与剧情”整理人物、地点、事件和伏笔。需要分享时，可在作品设置中给已有账户授予只读权限。

也可以导入 Markdown 或 DOCX 文稿。导入格式和限制见 [接口说明](contract.md)。项目提供 [原创示例文稿](../examples/harbor-sample.md) 供体验。

## 5. 可选配置 AI

不配置 AI 也可以管理作品和写作。需要模型功能时，管理员在“我的作品”或工作台打开“模型配置”，进入“模型配置向导”。

1. 在“聊天模型”中启用服务。
2. 填写服务商提供的兼容接口根地址、模型 ID 和 API 密钥。根地址通常以 `/v1` 结尾，具体以服务商说明为准。示例地址 `https://api.example.com/v1` 仅供说明。
3. 根据服务商要求调整输出上限和流式用量选项。点击“测试连接”前，确认允许发送固定测试文本及可能产生的费用。
4. 点击“保存配置”。测试通过后仍需保存。已保存的密钥不会再次显示。
5. 需要语义检索时，可在“向量检索”中配置独立服务，并填写固定模型版本标识。建立作品索引还需要作者确认外发范围。

更换服务地址时需要重新填写或明确删除旧密钥。服务兼容性、隐私和费用说明见 [模型配置与数据传输](ai.md)。

## 6. 常见问题

- 提示 Docker 未启动或无法访问时，先检查 Docker 是否运行、当前账户是否有权限。Windows 用户还需检查 WSL 集成。
- 构建失败时，检查网络和可用磁盘空间。保留 `.env` 与已有数据卷，先查看服务状态和日志。
- 地址打不开时，检查脚本显示的端口及服务状态。默认地址只允许从安装电脑本机访问。远程或公网使用需要管理员配置 HTTPS 反向代理和访问控制。
- API 测试失败时，核对根地址、模型 ID、密钥和网络。容器里的 `127.0.0.1` 指容器自身。
- 发送错误日志前，请先删除密钥、令牌、密码和文稿内容。

## 7. 日常维护

默认安装的服务可由安装者在项目目录执行以下命令。自定义项目名时请替换命令中的名称。

```bash
docker compose -f compose.yaml --env-file .env -p narrative-studio-public ps
docker compose -f compose.yaml --env-file .env -p narrative-studio-public stop
docker compose -f compose.yaml --env-file .env -p narrative-studio-public up -d --wait
```

停止服务会保留数据库卷。备份需同时保护数据库备份和原始 `.env` 中的加密密钥。升级、备份与恢复步骤见 [部署与恢复](deployment.md)。
