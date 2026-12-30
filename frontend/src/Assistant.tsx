import { useEffect, useRef, useState } from 'react'
import { RefreshCw, Sparkles } from 'lucide-react'
import { api, message, url, type Chapter, type ChapterSummary } from './api'
import { Field, Form } from './common'
import type { QuickRole } from './Manuscript'
import { MarkdownOutput } from './MarkdownOutput'

const roles = {
  coordinator: '创作协调', writer: '写作辅助', review: '审稿', character: '角色分析',
  plot: '剧情规划', world: '世界观', consistency: '一致性检查', memory: '长期记忆', storyboard: '影视分镜', screenplay: '影视改编',
}
type Role = keyof typeof roles
type Source = { kind: string; id: number; title: string; excerpt: string; revision?: number; paragraph?: number; chapter_id?: number | null }
type Proposal = { kind: string; title: string; body: string; version?: number; before?: string; selection?: boolean; warning?: string }
type Run = {
  external: boolean; id: number; thread_id: number; role: Role; prompt: string; output: string; status: string; error?: string
  sources: Source[]; traces: { tool: string; detail: string }[]; chapter_id?: number; proposal?: Proposal
  findings?: { code?: string; description: string; entities: number[]; sources: Source[] }[]
  execution?: { stages?: Record<string, { status: string }>; calls?: { role: string; model: string; milliseconds: number; usage: { total_tokens?: number } | null }[] }
  recoverable?: boolean
}
type Config = { model: string | null; endpoint: string | null; max_output_tokens?: number; embedding: boolean; index_identity?: string; embedding_config?: { endpoint: string; model: string; revision: string } }
type Memory = { id: number; text: string; run_id: number }
type Index = { id: number; model: string; revision: string; dimension: number | null; status: string; indexed: number; total: number; error?: string }
type IndexPolicy = { enabled: boolean; configuration_changed: boolean; worker_enabled: boolean; last_success?: string; error?: string }
type ContextPreview = {
  sources: { key: string; source: Source }[]
  history: { id: number; prompt: string; output: string }[]
  title: string; outline: string; work_digest: string
}
const statuses: Record<string, string> = {
  queued: '等待执行', running: '执行中', completed: '完成', cancelled: '已中断',
  failed: '失败', pending: '待审批', approved: '已批准', rejected: '已拒绝',
}
function findingLabel(code?: string) {
  if (code === 'foreshadow') return '待回收伏笔'
  if (['rule', 'event'].includes(code || '')) return '已标注矛盾'
  return '规则发现'
}

function Sources({ items, openChapter }: { items: Source[]; openChapter: (id: number) => void }) {
  return <>{items.map((source, index) => <blockquote key={index}>
    <strong>[{index + 1}] {source.title}</strong>
    {source.revision != null && ' · 版本 ' + source.revision}
    {source.paragraph != null && ' · 段落 ' + source.paragraph}
    <p>{source.excerpt}</p>
    {source.chapter_id && <button onClick={() => openChapter(source.chapter_id!)}>打开关联章节</button>}
  </blockquote>)}</>
}

function Difference({ before, after }: { before: string; after: string }) {
  let start = 0
  while (start < before.length && start < after.length && before[start] === after[start]) start++
  let end = 0
  while (end < before.length - start && end < after.length - start &&
    before[before.length - 1 - end] === after[after.length - 1 - end]) end++
  return <details open><summary>修改前后对比</summary>
    <p>原文</p><pre className="diff-before">{before.slice(0, start)}<del>{before.slice(start, before.length - end)}</del>{before.slice(before.length - end)}</pre>
    <p>建议</p><pre className="diff-after">{after.slice(0, start)}<ins>{after.slice(start, after.length - end)}</ins>{after.slice(after.length - end)}</pre>
  </details>
}

function ReviewBody({ before, body }: { before: string; body: string }) {
  const [value, setValue] = useState(body)
  return <>
    <Difference before={before} after={value} />
    <label>提案内容<textarea name="body" rows={5} required value={value} onChange={e => setValue(e.target.value)} /></label>
  </>
}

async function stream(path: string, signal: AbortSignal, update: (data: Run | { text: string }) => void) {
  const response = await fetch(url(path), { method: 'POST', headers: { 'X-Studio': '1' }, signal })
  if (!response.ok || !response.body) throw new Error(response.status === 429 ? '任务并发已满，请稍后重试' : '无法读取任务流')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    const blocks = buffer.split(/\r?\n\r?\n/)
    buffer = blocks.pop()!
    for (const block of blocks) {
      const data = block.split(/\r?\n/).filter(s => s.startsWith('data:')).map(s => s.slice(5).trimStart()).join('\n')
      if (data) update(JSON.parse(data))
    }
  }
}

export function Assistant({ path, chapter, chapters, updated, reviewSelection, quickRole, openChapter, memoryText,
  compact = false, prepare, guard, initialPrompt, openSettings, settingsEpoch = 0 }: {
  path: string; chapter?: Chapter; chapters: ChapterSummary[]; updated: (id: number) => Promise<void>; reviewSelection?: string; quickRole?: QuickRole
  openChapter: (id: number) => void
  memoryText?: string
  initialPrompt?: string
  compact?: boolean
  prepare?: () => Promise<boolean>
  guard?: (action: () => Promise<void>) => Promise<void>
  openSettings?: () => void
  settingsEpoch?: number
}) {
  const endpoint = path + '/ai'
  const [config, setConfig] = useState<Config>()
  const [runs, setRuns] = useState<Run[]>([])
  const [memories, setMemories] = useState<Memory[]>([])
  const [indexes, setIndexes] = useState<Index[]>([])
  const [indexPolicy, setIndexPolicy] = useState<IndexPolicy>()
  const [indexBusy, setIndexBusy] = useState(false)
  const stopIndex = useRef(false)
  const [sources, setSources] = useState<Source[]>()
  const [searchMode, setSearchMode] = useState('')
  const [role, setRole] = useState<Role>(memoryText ? 'memory' : reviewSelection ? 'review' : quickRole || 'consistency')
  const [useModel, setUseModel] = useState(false)
  const [thread, setThread] = useState<number>()
  const [error, setError] = useState('')
  const [view, setView] = useState('runs')
  const [preview, setPreview] = useState<ContextPreview>()
  const [previewSignature, setPreviewSignature] = useState('')
  const [selectedSources, setSelectedSources] = useState<string[]>([])
  const [selectedHistory, setSelectedHistory] = useState<number[]>([])
  const [includeOutline, setIncludeOutline] = useState(true)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [chapterId, setChapterId] = useState<number | ''>(chapter?.id ?? '')
  const [allRuns, setAllRuns] = useState(false)
  useEffect(() => {
    setChapterId(chapter?.id ?? '')
    setPreview(undefined)
    if (compact) setThread(undefined)
  }, [chapter?.id, compact])
  const visibleRuns = runs.filter(run => (!thread || run.thread_id === thread) &&
    (!compact || allRuns || !chapter || run.chapter_id === chapter.id))
  const running = useRef(new Map<number, AbortController>())
  const previousSettings = useRef(settingsEpoch)
  const local = ['memory', 'consistency', 'storyboard']
  const external = !!config?.model && (!local.includes(role) || useModel)
  function taskValues(values: FormData) {
    return {
      role, prompt: String(values.get('prompt') || '').trim(),
      chapter_id: Number(values.get('chapter_id')) || undefined,
      thread_id: thread,
      selection: role === 'review' ? String(values.get('selection') || '').trim() || undefined : undefined,
    }
  }
  async function previewContext(form: HTMLFormElement) {
    const values = new FormData(form)
    const task = taskValues(values)
    if (!task.prompt) { setError('请先填写任务要求。'); return }
    setPreviewBusy(true)
    setError('')
    try {
      if (prepare && !await prepare()) return
      const result = await api<ContextPreview>(endpoint + '/context', 'POST', task)
      setPreview(result)
      setPreviewSignature(JSON.stringify(task))
      setSelectedSources(result.sources.map(item => item.key))
      setSelectedHistory([])
      setIncludeOutline(true)
    } catch (e) { setError(message(e)) }
    finally { setPreviewBusy(false) }
  }
  function replace(run: Run) {
    setRuns(items => [run, ...items.filter(item => item.id !== run.id)])
  }
  async function load() {
    const [settings, items, memory] = await Promise.all([
      api<Config>(endpoint + '/config'), api<Run[]>(endpoint + '/runs'), api<Memory[]>(endpoint + '/memories'),
    ])
    setConfig(settings)
    setRuns(items)
    setMemories(memory)
  }
  async function loadIndexes() {
    const [items, policy] = await Promise.all([
      api<Index[]>(endpoint + '/indexes'), api<IndexPolicy>(endpoint + '/indexes/auto'),
    ])
    setIndexes(items)
    setIndexPolicy(policy)
  }
  async function buildIndex(id?: number) {
    const destination = config?.embedding_config
    if (!config?.index_identity || !destination ||
      !confirm('将作品正文和正式设定发送至 ' + destination.endpoint + '（' + destination.model + '）建立索引？')) return
    setIndexBusy(true)
    stopIndex.current = false
    try {
      const consent = { destination: config.index_identity }
      let index = id ? indexes.find(item => item.id === id)! : await api<Index>(endpoint + '/indexes', 'POST', consent)
      while (!stopIndex.current && index.status === 'building') {
        index = await api<Index>(endpoint + '/indexes/' + index.id + '/step', 'POST', consent)
        await loadIndexes()
      }
    } catch (e) { setError(message(e)) }
    finally { setIndexBusy(false); await loadIndexes().catch(e => setError(message(e))) }
  }
  useEffect(() => {
    load().catch(e => setError(message(e)))
    const controllers = running.current
    return () => { controllers.forEach(c => c.abort()) }
  }, [endpoint])
  useEffect(() => {
    if (previousSettings.current === settingsEpoch) return
    previousSettings.current = settingsEpoch
    setPreview(undefined)
    setPreviewSignature('')
    api<Config>(endpoint + '/config').then(setConfig).catch(e => setError(message(e)))
  }, [endpoint, settingsEpoch])
  async function start(run: Run) {
    const controller = new AbortController()
    running.current.set(run.id, controller)
    replace(run)
    try {
      await stream(endpoint + '/runs/' + run.id + '/stream', controller.signal, data => {
        if ('text' in data) setRuns(list => list.map(item => item.id === run.id ? { ...item, output: item.output + data.text } : item))
        else replace(data)
      })
    } catch {
      if (!controller.signal.aborted) setError('任务流连接中断，请刷新任务状态')
    } finally {
      running.current.delete(run.id)
      if (!controller.signal.aborted) await load().catch(e => setError(message(e)))
    }
  }
  async function command(run: Run, action: string, body?: unknown) {
    if (action === 'resume' && run.external && !confirm('恢复任务会再次将相关作品内容发送至 ' + config?.endpoint + '，是否同意？')) return
    try {
      const result = await api<Run>(endpoint + '/runs/' + run.id + '/' + action, 'POST', action === 'resume' && run.external ? { external: true } : body)
      if (action === 'cancel') running.current.get(run.id)?.abort()
      replace(result)
      if (action === 'resume') await start(result)
      if (action === 'approve') {
        if (run.chapter_id && run.proposal?.kind === 'chapter') await updated(run.chapter_id)
        await load()
      }
    } catch (e) { setError(message(e)) }
  }
  return <section className={'section assistant' + (compact ? ' assistantCompact' : '')}>
    {!compact && <header className="sectionHead"><div><span className="eyebrow">CREATIVE ASSISTANT</span><h1>创作助手</h1>
      <p className="subtle">围绕作品资料开展创作任务，审阅建议后再写入。</p></div>
      {openSettings && <button className="secondary" onClick={openSettings}>模型配置向导</button>}
      <button className="secondary" onClick={() => load().catch(e => setError(message(e)))}><RefreshCw />刷新状态</button></header>}
    {compact && openSettings && <button className="secondary" onClick={openSettings}>模型配置向导</button>}
    {!compact && <nav>{Object.entries({ runs: '任务', search: '检索', memories: '长期记忆', indexes: '向量索引' }).map(([key, label]) =>
      <button key={key} className={key === view ? 'active' : ''} onClick={() => {
        setView(key)
        if (key === 'indexes') loadIndexes().catch(e => setError(message(e)))
      }}>{label}</button>)}</nav>}
    {error && <p role="alert">{error}</p>}
    {view === 'search' && <>
      <Form action="检索" submit={async values => {
        const query = String(values.get('q'))
        if (values.get('semantic') === 'on' && config?.index_identity) {
          const result = await api<{ results: Source[]; mode: string; reason?: string }>(endpoint + '/search', 'POST', {
            query, destination: config.index_identity,
          })
          setSources(result.results)
          setSearchMode(result.reason || '混合检索')
        } else {
          setSources(await api<Source[]>(endpoint + '/search?q=' + encodeURIComponent(query)))
          setSearchMode('本地词项检索')
        }
      }}>
        <Field name="q" label="关键词" required />
        {config?.embedding_config && <label className="check"><input type="checkbox" name="semantic" />
          同意将检索问题发送至 {config.embedding_config.endpoint} 进行语义检索</label>}
      </Form>
      {searchMode && <small>{searchMode}</small>}
      {sources && (sources.length ? <Sources items={sources} openChapter={openChapter} /> : <p>没有匹配结果</p>)}
    </>}
    {view === 'memories' && memories.map(m => <article key={m.id} className="run">
      <p>{m.text}</p>
      <button onClick={async () => {
        if (!confirm('删除这条记忆？')) return
        try {
          await api(endpoint + '/memories/' + m.id, 'DELETE')
          setMemories(items => items.filter(item => item.id !== m.id))
        } catch (e) { setError(message(e)) }
      }}>删除记忆</button>
    </article>)}
    {view === 'indexes' && <>
      <p>{config?.embedding_config ? '向量服务 ' + config.embedding_config.endpoint : '未配置向量服务，使用本地词项检索。'}</p>
      {indexPolicy && <div className="statPanel">
        <h2>自动增量索引</h2>
        <p className="subtle">{indexPolicy.configuration_changed ? '服务配置已变化，请重新授权。' :
          indexPolicy.enabled ? '已授权后台更新。修改的片段会重新发送至向量服务。' : '默认关闭。开启后，后台会持续处理变更的正式资料。'}</p>
        {!indexPolicy.worker_enabled && <p>管理员已关闭后台索引进程。</p>}
        {indexPolicy.error && <p role="alert">{indexPolicy.error}</p>}
        {indexPolicy.last_success && <small>最近检查 {new Date(indexPolicy.last_success).toLocaleString()}</small>}
        {indexPolicy.configuration_changed && <button className="secondary" onClick={async () => {
          try {
            await api(endpoint + '/indexes/auto', 'POST', { destination: '', enabled: false })
            await loadIndexes()
          } catch (e) { setError(message(e)) }
        }}>撤销旧授权</button>}
        <button className="secondary" disabled={!indexPolicy.enabled && !config?.index_identity} onClick={async () => {
          const enable = !indexPolicy.enabled
          if (enable && !confirm('允许后台持续将变更的正文和正式设定发送至 ' + config?.embedding_config?.endpoint + '？')) return
          try {
            await api(endpoint + '/indexes/auto', 'POST', { destination: config?.index_identity || '', enabled: enable })
            await loadIndexes()
          } catch (e) { setError(message(e)) }
        }}>{indexPolicy.enabled ? '关闭自动索引' : '授权自动索引'}</button>
      </div>}
      {config?.embedding && <button disabled={indexBusy} onClick={() => buildIndex()}>建立新索引</button>}
      {indexBusy && <button onClick={() => { stopIndex.current = true }}>暂停索引</button>}
      {indexes.map(index => <article className="run" key={index.id}>
        <strong>{index.model} · {index.revision}</strong>
        <p>{index.status} · {index.indexed}/{index.total} · 维度 {index.dimension ?? '未知'}</p>
        {index.error && <p role="alert">{index.error}</p>}
        {index.status === 'building' && <button disabled={indexBusy} onClick={() => buildIndex(index.id)}>继续索引</button>}
        {index.status === 'stale' && <button disabled={indexBusy} onClick={() => buildIndex()}>更新索引</button>}
        {index.status === 'archived' && <button disabled={indexBusy} onClick={async () => {
          try { await api(endpoint + '/indexes/' + index.id + '/rollback', 'POST'); await loadIndexes() }
          catch (e) { setError(message(e)) }
        }}>恢复此索引</button>}
      </article>)}
    </>}
    {view === 'runs' && <>
      <Form key={compact ? chapter?.id : 'task'} action="提交任务" submit={async values => {
        if (prepare && !await prepare()) return
        const task = taskValues(values)
        if (external && (!preview || previewSignature !== JSON.stringify(task))) {
          setError('任务内容已变化，请先预览上下文。')
          return
        }
        const run = await api<Run>(endpoint + '/runs', 'POST', {
          ...task, external: values.get('external') === 'on',
          context_selection: external && preview ? {
            sources: selectedSources, history: selectedHistory, outline: includeOutline,
            work_digest: preview.work_digest,
          } : undefined,
          request_key: crypto.randomUUID(),
        })
        setPreview(undefined)
        setError('')
        setThread(run.thread_id)
        void start(run)
      }}>
        <div className="formHeading"><span className="iconTile"><Sparkles /></span>
          <div><h2>创建创作任务</h2><p className="subtle">选择角色和关联章节，描述你希望完成的工作。</p></div>
        </div>
        <div className="filters">
          <label>创作角色
          <select aria-label="助手角色" value={role} onChange={e => { setRole(e.target.value as Role); setUseModel(false) }}>
            {Object.entries(roles).map(([key, name]) => <option key={key} value={key} disabled={!config?.model && !local.includes(key)}>{name}</option>)}
          </select>
          </label>
          <label>关联章节
          <select aria-label="关联章节" name="chapter_id" value={chapterId} onChange={e => {
            setChapterId(Number(e.target.value) || ''); setPreview(undefined)
          }}>
            <option value="">整部作品</option>
            {chapters.map(c => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
          </label>
          <label>任务会话
          <select aria-label="会话" value={thread || ''} onChange={e => setThread(Number(e.target.value) || undefined)}>
            <option value="">新会话</option>
            {[...new Set(runs.map(r => r.thread_id))].map(id => <option key={id} value={id}>会话 {id}</option>)}
          </select>
          </label>
        </div>
        <Field name="prompt" label={role === 'memory' ? '记忆内容' : '任务要求'} multiline required
          value={initialPrompt || (role === 'memory' && memoryText ? memoryText : quickRole ? { writer: '续写下一段，衔接本章。', plot: '结合本章提出剧情推进建议。',
            character: '分析本章人物的行为和动机。', consistency: '检查本章与正式设定的一致性。' }[quickRole] : undefined)}
          placeholder="描述目标、需要关注的细节和期望的输出形式…" />
        {role === 'review' && <Field name="selection" label="可选选区（章节中唯一出现的原文）" value={reviewSelection} multiline />}
        {config?.model && local.includes(role) && <label className="check">
          <input type="checkbox" checked={useModel} onChange={e => setUseModel(e.target.checked)} />使用模型辅助</label>}
        {external && <label key={role} className="check"><input type="checkbox" name="external" required />
          我同意将任务及所选作品资料发送至 {config?.endpoint}（{config?.model}）</label>}
        {external && <div className="contextPanel">
          <button type="button" className="secondary" disabled={previewBusy}
            onClick={e => { if (e.currentTarget.form) void previewContext(e.currentTarget.form) }}>
            {previewBusy ? '正在检索…' : '预览上下文'}
          </button>
          {preview && <>
            <p className="subtle">选择允许发送的资料。任务要求和作品名称始终发送。更改任务后请重新预览。</p>
            <label className="check"><input type="checkbox" checked={includeOutline}
              onChange={e => setIncludeOutline(e.target.checked)} />包含作品大纲</label>
            {includeOutline && preview.outline && <details><summary>查看大纲</summary><p>{preview.outline}</p></details>}
            {preview.sources.length ? preview.sources.map(({ key, source }) => <div className="contextSource" key={key}>
              <label className="check"><input type="checkbox" checked={selectedSources.includes(key)}
                onChange={e => setSelectedSources(list => e.target.checked ? [...list, key] : list.filter(k => k !== key))} />
                {source.title} · {source.kind}</label>
              <details><summary>查看片段</summary><p>{source.excerpt}</p></details>
            </div>) : <p className="subtle">没有检索到相关来源。</p>}
            {preview.history.map(item => <div className="contextSource" key={item.id}>
              <label className="check"><input type="checkbox" checked={selectedHistory.includes(item.id)}
                onChange={e => setSelectedHistory(list => e.target.checked ? [...list, item.id] : list.filter(id => id !== item.id))} />
                包含历史任务 · {item.prompt.slice(0, 40)}</label>
              <details><summary>查看历史内容</summary><p>{item.prompt}</p><p>{item.output}</p></details>
            </div>)}
            <small>已选择 {selectedSources.length} 个片段和 {selectedHistory.length} 条历史。约 {
              (preview.sources.filter(item => selectedSources.includes(item.key)).reduce((n, item) => n + item.source.excerpt.length, 0) +
                preview.history.filter(item => selectedHistory.includes(item.id)).reduce((n, item) => n + item.prompt.length + item.output.length, 0) +
                (includeOutline ? preview.outline.length : 0) + 1000).toLocaleString()
            } 字符，含提示模板。实际 Token 以服务报告为准。规则检查详情保留在本地。</small>
          </>}
        </div>}
        {!config?.model && <small>本地模式支持一致性检查、长期记忆与分镜提取。{!openSettings && ' 需要模型时请联系工作室管理员。'}</small>}
        {external && config?.max_output_tokens && <small>单次模型请求输出上限 {config.max_output_tokens.toLocaleString()} Token，实际用量取决于服务商。</small>}
      </Form>
      <div className="listHeading"><h2>任务记录</h2><span>{visibleRuns.length} 条</span></div>
      {compact && <label className="check"><input type="checkbox" checked={allRuns} onChange={e => setAllRuns(e.target.checked)} />显示全部章节任务</label>}
      {!visibleRuns.length &&
        <div className="inlineEmpty"><Sparkles /><p>还没有任务记录。提交任务后，执行状态和建议会显示在这里。</p></div>}
      {visibleRuns.map(run => <article className="run" key={run.id}>
        <header><strong>{roles[run.role]}</strong><small className={'statusBadge ' + run.status}>{statuses[run.status] || run.status}</small></header>
        <p>{run.prompt}</p>
        {run.error && <p role="alert">{run.error}</p>}
        {run.output && <MarkdownOutput text={run.output} />}
        {run.findings?.map((finding, i) => <div className="finding" key={i}>
          <small className="statusBadge">{findingLabel(finding.code)}</small> <strong>{finding.description}</strong>
          <Sources items={finding.sources} openChapter={openChapter} /></div>)}
        {run.sources?.length > 0 && <details><summary>原文依据</summary><Sources items={run.sources} openChapter={openChapter} /></details>}
        {run.traces?.length > 0 && <details><summary>工具调用</summary>
          {run.traces.map((trace, i) => <p key={i}>{trace.tool} · {trace.detail}</p>)}
        </details>}
        {run.execution?.stages && <details><summary>阶段状态</summary>
          {Object.entries(run.execution.stages).map(([name, stage]) => <p key={name}>{roles[name as Role] || name} · {statuses[stage.status] || stage.status}</p>)}
        </details>}
        {run.execution?.calls?.map((call, i) => <small key={i}>{call.model} · {call.milliseconds} ms · Token {call.usage?.total_tokens ?? '未知'}</small>)}
        {run.status === 'running' && run.recoverable && <button onClick={() => command(run, 'resume')}>重新排队过期任务</button>}
        {run.status === 'running' && !run.recoverable && !running.current.has(run.id) && <button onClick={() => start(run)}>连接任务流</button>}
        {['queued', 'running'].includes(run.status) && <button onClick={() => command(run, 'cancel')}>中断任务</button>}
        {['cancelled', 'failed'].includes(run.status) && <button onClick={() => command(run, 'resume')}>
          {run.role === 'coordinator' ? '重试并复用已完成阶段' : '重新执行任务'}</button>}
        {run.status === 'pending' && run.proposal && <Form action="批准写入" submit={async values => {
          const proposal = run.proposal!
          const description = proposal.kind === 'chapter' ? (run.role === 'writer' ? '追加至' : '应用修改至') + '「' + proposal.title + '」' : '保存此提案'
          if (confirm('确认' + description + '？')) {
            const apply = () => command(run, 'approve', { ...Object.fromEntries(values), version: proposal.version })
            if (guard) await guard(apply)
            else await apply()
          }
        }}>
          {run.proposal.kind === 'chapter'
            ? <strong>{run.role === 'writer' ? '追加至' : '保留格式的文本修改'}「{run.proposal.title}」 · 版本 {run.proposal.version}</strong>
            : <Field name="title" label="提案标题" value={run.proposal.title} required />}
          {run.proposal.warning && <p role="alert">{run.proposal.warning}。请调整建议后提交，或在编辑器中手动合并。</p>}
          {run.proposal.before !== undefined
            ? <ReviewBody before={run.proposal.before} body={run.proposal.body} />
            : <Field name="body" label="提案内容" value={run.proposal.body} multiline required />}
          <button type="button" onClick={() => command(run, 'reject')}>拒绝提案</button>
        </Form>}
      </article>)}
    </>}
  </section>
}
