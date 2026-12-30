# 创作助手与知识检索

API 前缀为 /api/works/{work_id}/ai。仅作品作者可访问。写请求须包含 X-Studio: 1。所有设定、记忆和正文写入都需要作者批准。

## 模型配置向导

管理员登录后，在作品列表、工作台或创作助手中打开“模型配置向导”。选择聊天模型或向量检索，启用服务并填写根地址、模型 ID 和 API 密钥。向量服务还需填写固定版本标识。无密钥的本地服务可以留空密钥。

向导可测试连接。测试会向目标服务发送固定文本，可能产生费用，确认后才会发出请求。测试成功后仍需保存配置。配置对整个工作室生效，只有管理员可以修改。已保存的密钥不会返回浏览器。更换地址时须重新填写或明确删除原密钥，关闭服务并保存会删除该服务密钥。

配置在数据库中使用 pgcrypto 加密。部署时请单独保护并备份 `STUDIO_SETTINGS_KEY`。拥有数据库和密钥访问权限的管理员仍可解密配置。

## 模型配置与隐私

首次保存网页配置前，旧实例可继续使用下列环境变量。保存后数据库配置优先。密钥不要填入源码、日志或聊天。部署与升级步骤见 [部署文档](deployment.md)。

| 环境变量 | 用途 |
|---|---|
| STUDIO_LLM_BASE_URL | 完整聊天 API 根地址，通常包含 /v1，以服务实际支持路径为准 |
| STUDIO_LLM_MODEL | 服务实际支持的聊天模型 ID |
| STUDIO_LLM_API_KEY | 服务端私有 Bearer 凭证 |
| STUDIO_LLM_MAX_TOKENS | 输出 Token 上限，限制在 128–16384，默认 8192 |
| STUDIO_LLM_STREAM_USAGE | 默认 1 请求流用量，服务不支持时可设为 0 |
| STUDIO_AI_CONCURRENCY | 单进程并发上限，限制在 1–4，默认 2 |
| STUDIO_EMBEDDING_BASE_URL | 独立向量服务根地址 |
| STUDIO_EMBEDDING_MODEL | 向量模型 ID |
| STUDIO_EMBEDDING_REVISION | 固定模型权重及预处理版本标识，必填 |
| STUDIO_EMBEDDING_API_KEY | 可选独立向量服务凭证 |

服务地址只接受 HTTPS 或回环 HTTP，不能包含凭证、查询参数和片段。目标地址由管理员配置，普通作者不能指定。Compose 可通过私有 .env 注入初始环境变量，请限制文件访问权限。

GET /config 返回聊天模型和目的地、独立向量配置及索引目的地标识。每次外部任务和重试均需作者确认。请求可能包含作品标题、大纲、任务要求、选定章节、检索来源、正式设定、关系、已确认记忆、规则结果和最近三次已完成对话。查询向量只发送检索问题。建立索引时发送作品正文和正式设定等片段。中转服务可能保存提示词，部署者应先核对留存与训练条款。未经批准的模型输出不会自动成为正式设定。

## 任务与审批

| 接口 | 行为 |
|---|---|
| POST /runs | 输入 role、prompt、可选 chapter_id、thread_id、selection、request_key、external。相同请求标识与参数复用任务，冲突返回 409 |
| GET /runs、GET /runs/{id} | 查询任务、来源、提案、阶段状态及模型调用用量 |
| POST /runs/{id}/stream | 启动排队任务或连接运行中任务，SSE 包含 state、delta、done |
| POST /runs/{id}/cancel | 中断任务，迟到的模型输出不能覆盖后续状态 |
| POST /runs/{id}/resume | 将失败或中断任务重新排队，外部任务提交 external=true 重新确认 |
| POST /runs/{id}/approve | 提交作者确认的 title、body、version。正文提案必须提供 body 和原版本号 |
| POST /runs/{id}/reject | 拒绝提案并保留任务 |
| GET /memories、DELETE /memories/{id} | 查询或删除已确认记忆 |

后台线程执行任务，浏览器断线后继续运行。重连读取数据库中的快照，避免重复调用。单进程部署使用数据库锁控制运行数量。服务重启后未完成的任务可在五分钟无更新后重新排队。取消期间正在等待的网络请求可能持续到返回或超时。协调任务在上下文和模型配置指纹不变时复用已完成的角色、剧情阶段，综合输出重新执行。其他任务重新执行。模型用量未返回时显示未知，调用记录保存耗时和模型名。运行时限制上下文为 48000 字符、输出为 50000 字符。服务异常不会自动发起付费重试。

角色分析、剧情规划、外部一致性检查与协调任务使用结构化结论，服务端校验来源编号并区分事实、推断、建议和不确定项。编号有效不代表结论一定正确，仍需作者核对。模型无法直接执行 SQL 或写入作品。角色阶段只保存可展示的结论和依据。

审稿可从编辑器选择正文并进入选区审稿，也可输入章节中唯一出现的选区。提案绑定章节与版本，展示修改前后文本。服务端只在可安全修改的文本节点内应用变更，保留其他格式。跨格式边界、换段或复杂结构变更需要作者在编辑器手动合并。旧版本和重复批准返回 409。历史版本可恢复并产生新版本。整章审稿限 16000 字和 255 个片段，局部选区限 6000 字。

| 角色 | 行为 |
|---|---|
| memory | 本地输入或模型提炼，批准后保存记忆 |
| storyboard | 本地抽取正文片段或模型生成分镜，批准后保存条目 |
| screenplay | 根据章节生成剧本提案，整章限 16000 字和 255 片段 |
| consistency | 本地规则检查，可结合模型语义结论 |
| writer | 生成写作建议，关联章节时可批准追加 |
| review | 生成保留格式的文本修改提案 |
| world | 批准后创建正式自定义设定 |
| character、plot | 带来源编号的角色与剧情分析 |
| coordinator | 角色分析、剧情规划及综合建议 |

## 检索与索引

GET /search?q=关键词 执行本地检索。POST /search 接收 query 和 destination，后者使用配置返回的 index_identity，作者确认后可使用语义检索。服务不可用或索引未就绪时明确返回本地降级状态。

本地检索使用中文单字、双字词与其他文字词项、文档频率和 384 维哈希向量。作品、分卷和章节大纲分别索引，正文按富文本顶层块每 700 字分片。仅正式设定、正式关系和已确认记忆参与。命中实体后沿关系补充最多四条来源。来源记录章节、版本、段落和偏移。

GET /indexes 查询索引状态。POST /indexes 接收 destination 后创建或继续构建索引。POST /indexes/{id}/step 每次最多处理 16 个片段，失败可重试。POST /indexes/{id}/rollback 恢复与当前内容完全匹配的历史索引。索引按服务地址、模型、版本和分块规则隔离，记录实际向量维度。完成后查询整个匹配索引的余弦距离，当前采用精确扫描。内容变化在下次检索或索引操作时使旧索引失效。更新时复用未变化的向量，作者需再次确认发送变更内容。关闭浏览器会暂停索引，重新打开后可继续。索引失效期间使用本地检索。

## 本地 Qwen

可选服务脚本 scripts/embedding_server.py 使用 PyTorch、Transformers、FastAPI 和 Uvicorn。模型文件须预先下载到受保护目录，脚本只读取本地文件，默认监听回环。请固定权重及分词器版本，记录校验值，模型变更时更新 STUDIO_EMBEDDING_REVISION 并重新建索引。具体模型信息见 [Qwen 官方模型卡](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)。

    python scripts/embedding_server.py --model-path /私有模型目录 --device cuda --port 28115

本机直接运行后端时，向量根地址可设置为 http://127.0.0.1:28115/v1。容器内的回环地址属于容器自身。容器部署需由管理员提供可达且受保护的 HTTPS 向量服务，或另行部署经过审查的私有网络方案。默认 Compose 不启动模型，不自动下载权重。

## 规则检查数据

仅使用正式条目。时间使用 ISO 8601，未注明时区视为 UTC。每条 finding 包含 code、description、entities、sources。没有结构化证据时跳过对应判断。

| 检查 | 所需字段 |
|---|---|
| 人物状态 | state.data 的 character_id、event_id、status 或 place_id |
| 时间 | event.data 的 world_time、end_time |
| 人物知识 | event.data.requires_knowledge_ids 和 knowledge.data.event_id |
| 物品归属 | 同时刻 event.data 的 item_id 与 owner_id |
| 行动距离 | event.data 的 character_ids、place_id、world_time、end_time 和 max_speed_kmh |
| 世界规则与事件矛盾 | event.data 的 violates_rule_ids、contradicts_event_ids |
| 伏笔 | foreshadow.data.stage |

可选 CPU 容器方案使用 compose.embedding.yaml。先将完整模型文件放入独立受保护目录，设置 STUDIO_EMBEDDING_MODEL_DIR 为其绝对路径，并将 STUDIO_EMBEDDING_REVISION 设置为固定版本标识。服务只在 Compose 私有网络监听，不映射宿主机端口。此方案额外需要模型内存和镜像空间。默认内存上限为 6 GiB，请按主机容量评估。镜像构建需要访问 Python 和 PyTorch 软件源。

    docker compose -f compose.yaml -f compose.embedding.yaml config --quiet
    docker compose -f compose.yaml -f compose.embedding.yaml up -d --build --wait

内部 HTTP 仅在显式启用时允许固定的 embedding:8080/v1 地址。启用前应核查镜像来源、模型文件校验值和资源限制。

## 0.5.1 来源选择与自动索引

POST /context 使用任务参数生成本地上下文预览，不调用模型。外部任务可提交 context_selection，指定来源键、历史对话及上下文指纹。执行前重新计算并校验指纹，来源变化时须重新预览。预览来源使用本地检索，作者仍需核对提示、作品标题和所选来源的外发范围。

GET /indexes/auto 查询当前作品的后台授权与状态。POST /indexes/auto 接收 enabled 和 destination，开启时须使用当前 index_identity。关闭后不再启动后续批次，已发出的请求可能继续至返回或超时。配置变化后旧授权不再生效。后台索引可能消耗向量服务资源或产生费用，须由作者主动授权。设置 STUDIO_INDEX_WORKER=0 可由管理员禁用后台进程。

后台每约 10 秒检查到期作品，每批最多 16 个片段，完整后约 60 秒再检查，失败约 5 分钟后重试。多进程以 PostgreSQL 会话锁协调。索引采用内容指纹复用未变更向量。当前仍需扫描作品索引以发现变化，大作品的资源消耗尚待测量。

## 0.5.2 输出长度

STUDIO_LLM_MAX_TOKENS 控制每次聊天请求的最大输出，默认 8192，允许 128–16384。无效值回退到 8192。服务商可能有更低的限制，部分模型的推理 Token 也可能计入输出预算。提高上限可能增加单次费用及等待时间。任务达到上限会保留已接收的正文输出并报告截断，未完成提案不会自动写入。助手页面显示当前配置的单次上限。管理员可在模型配置向导中调整上限，保存后对后续任务生效。

## 文稿侧边栏

在文稿工具栏点击创作助手图标打开侧栏。选区审稿和创作快捷菜单也会打开侧栏。任务预览、提交和审批前保存当前文稿，审批后刷新对应章节。窄屏使用浮层，宽屏并排展示。完整的检索、记忆和索引管理仍可从顶部创作助手入口访问。

## 选区与输出展示

在正文选中文字后使用悬浮工具条发起润色、审稿或记忆提案。侧栏左边缘可拖动，也可聚焦后用方向键调整。模型输出支持标题、列表、表格和代码块。原始 HTML 和图片不执行或加载，外部链接需主动点击。
