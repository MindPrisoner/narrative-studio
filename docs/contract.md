# 业务接口 v1

同源 /api，JSON 请求与返回，错误 {"detail":"..."}。写请求带 X-Studio: 1，浏览器自动发送 HttpOnly 会话 Cookie。所有 ID 为整数，时间为 ISO 8601 UTC。下文 W 表示 /works/{work_id}，C 表示 W/chapters/{chapter_id}。DELETE 返回 204。列表为数组。

## 身份与作品

- POST /auth/register、/auth/login {username,password} 返回 {id,username}，管理员额外返回 is_admin=true。用户名 2–64 字符，密码 10–128 字符。GET /auth/me 返回同结构，POST /auth/logout 返回 204。
- GET /works，POST /works {title,outline?}，GET W，PUT W {title,outline,version} 返回 {id,title,outline,version,created_at,updated_at,is_owner}。DELETE W。
- GET W/readers、POST W/readers {username}、DELETE W/readers/{user_id} 由作者管理，读者资料为 {id,username}。GET /works 包含已获授权的作品，is_owner=false 表示仅可读取作品、章节、版本、批注、统计、世界观、关系和导出文件。AI 和写操作仅限作者。
- GET W/volumes，POST W/volumes {title,outline?,position?}，PUT W/volumes/{id} {title,outline,position,version} 返回 {id,title,outline,position,version}。DELETE 空卷。
- GET W/chapters（可选 ?q=全文搜索）返回 [{id,title,volume_id,position,version,word_count,updated_at}]。POST W/chapters {title,volume_id?,outline?,position?,content?}，GET C，PUT C {title,volume_id,outline,position,content,version} 返回章节详情，即列表项加 outline 和 content。volume_id 可为 null，position 默认按创建顺序，content 为 TipTap JSON 文档，默认空文档。DELETE C。
- GET C/versions 返回 [{version,title,word_count,created_at}]，GET C/versions/{version} 返回章节详情，POST C/versions/{version}/restore {version:当前版本号} 返回新章节详情。所有 PUT 和恢复以版本号控制并发，冲突返回 409。
- GET C/comments，POST C/comments {text,quote?,version:当前章节版本}，PUT C/comments/{id} {resolved:boolean} 返回 {id,text,quote,version,resolved,created_at}。DELETE C/comments/{id}。
- GET W/stats 返回 {word_count,chapter_count,volume_count}。GET C/export?format=md|docx 下载。POST W/import，multipart 表单 file (.md 或 .docx)，可选 volume_id，返回新章节详情。文件上限 4 MiB，DOCX 解压上限 16 MiB。Markdown 使用 UTF-8，仅允许下划线 HTML 标签。DOCX 仅处理正文段落及常用标题、引用和列表样式，复杂布局、图片、表格、嵌套及自定义编号可能丢失。
- TipTap 文档支持 doc、paragraph、heading（1–6）、blockquote、bulletList、orderedList、listItem、horizontalRule、hardBreak、text，文本格式支持 bold、italic、underline、strike。

## 工作室配置

- GET /setup/status 返回 {available}。POST /setup/admin {username,password,token} 使用部署初始化令牌创建首位管理员，或验证已有账户密码后提升权限。已有管理员时返回 409。
- GET /admin/model-settings 仅管理员可访问，返回 version、writable、source、chat、embedding。服务信息包含 url、model、has_key。聊天另含 max_tokens 和 stream_usage，向量另含 revision。密钥不会返回。
- PUT /admin/model-settings 接收 {version,chat,embedding}。服务字段包含 url、model、key、clear_key，key 留空会保留原密钥。修改地址时必须重新填写或明确删除密钥。版本冲突返回 409。
- POST /admin/model-settings/test 接收 {kind,settings,confirm_external:true}。kind 为 chat 或 embedding，settings 与保存请求同结构。测试会向服务发送固定文本，可能产生费用。测试不会保存配置。

## 世界观和剧情

- GET W/entries 可选 ?kind=...&status=...；POST W/entries，GET/PUT/DELETE W/entries/{id}。新增 {kind,title,body?,status?,category?,data?,chapter_id?}，更新同结构加 version。返回 {id,kind,title,body,status,category,data,chapter_id,version,updated_at}。
- kind 固定枚举 character, state, place, nation, organization, item, ability, rule, custom, event, plot, foreshadow, growth, knowledge, scene, storyboard。status 为 draft（默认）或 canon。category 自定义分类，body 为纯文本，data 为 JSON 对象，chapter_id 可为 null。
- data 约定 event 使用 world_time（ISO 8601 字符串）、narrative_order（整数）、plot_id；state、growth、knowledge 使用 character_id 和 event_id；foreshadow 使用 stage（planted、developing、resolved）和 resolved_chapter_id；place 可使用 latitude、longitude。关联 ID 必须属于当前作品，删除被引用的记录前需要先解除引用。条目类型创建后固定。
- GET W/relations，POST W/relations，PUT/DELETE W/relations/{id}。新增 {source_id,target_id,label,body?,status?,chapter_id?}，更新同结构加 version。返回 {id,source_id,target_id,label,body,status,chapter_id,version,updated_at}。端点为同作品 entry，status 同上。

场景的 data 支持 character_ids、place_id、time、action、dialogue。分镜的 data 支持 scene_id、chapter_version 和 shots 数组。每个镜头的 number 从 1 连续编号，支持 paragraph、offset、excerpt、shot_size、camera、sound、duration_seconds。时长单位为秒。

影视剧本使用 screenplay 类型，data.scene_ids 保存有序且不重复的场景 ID。GET W/screenplays/{id}/export?format=md|docx 导出场景标题、地点、时间、动作与对白。GET W/storyboards/{id}/sheet 下载分镜 SVG 画板，包含景别、机位与原文片段。镜头的 subject_position 支持 left、center、right，编辑器实时显示构图示意。

## Python 模型

app.models 提供 User(id,username), Work(id,owner_id,title,outline,version), Volume(id,work_id,title,outline,position,version), Chapter(id,work_id,volume_id,title,outline,position,content,plain_text,version,word_count), Entry 和 Relation（返回字段及 work_id）。app.works.owned_work(db,user,work_id) 默认只允许作者，read_only=True 包含获授权的读者，lock=True 仅限作者并锁定作品行。app.auth.current_user 供 Depends 使用。

## 0.5.1 接口补充

- POST /api/works/{work_id}/chapters/reorder 接收完整章节顺序和版本映射，版本变化时返回冲突。
- POST /api/works/{work_id}/chapters/{chapter_id}/checkpoint 为当前版本记录手动检查点。
- GET /api/works/{work_id}/stats/activity 返回按 UTC 日期汇总的 30 天字数净变化。
- POST /api/works/{work_id}/ai/context 返回无需外部调用的上下文预览。
- GET、POST /api/works/{work_id}/ai/indexes/auto 查询或更新后台索引授权。
