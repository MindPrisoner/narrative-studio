import { lazy, Suspense, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowDown, ArrowLeft, ArrowUp, ArrowUpRight, BarChart3, BookOpen, BookText, ChevronRight, FilePlus, FolderPlus, GripVertical, ListOrdered, LogOut, Menu, Network,
  Pencil, Plus, Search, Settings, Sparkles, Trash2, Upload, X,
} from 'lucide-react'
import { api, ApiError, message, type Chapter, type ChapterSummary, type User, type Volume, type Work } from './api'
import { Dialog, Field, Form } from './common'
import { ModelSettings } from './ModelSettings'
import { chapterKey, readSetting, workspaceKey, writeSetting } from './storage'
import type { EditorHandle, QuickRole } from './Manuscript'
import { clampSidebar, SidebarResizer } from './SidebarResizer'
import './studio.css'

const Manuscript = lazy(() => import('./Manuscript').then(module => ({ default: module.Manuscript })))
const World = lazy(() => import('./World').then(module => ({ default: module.World })))
const Assistant = lazy(() => import('./Assistant').then(module => ({ default: module.Assistant })))
const Statistics = lazy(() => import('./Statistics').then(module => ({ default: module.Statistics })))

function Brand() {
  return <div className="brand"><span className="brandMark"><BookOpen /></span><span>Narrative Studio</span></div>
}

function StudioArtwork() {
  return <svg className="studioArtwork" viewBox="0 0 440 270" aria-hidden="true">
    <defs>
      <linearGradient id="pageGlow" x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="#f1e6ca" /><stop offset="1" stopColor="#a5c9c1" />
      </linearGradient>
    </defs>
    <g fill="none" stroke="#75a99f" opacity=".48">
      <ellipse cx="220" cy="142" rx="193" ry="79" transform="rotate(-12 220 142)" />
      <ellipse cx="220" cy="142" rx="165" ry="106" transform="rotate(13 220 142)" strokeDasharray="3 6" />
      <path d="M25 215 Q220 252 415 198 M54 53 Q220 13 388 58" />
    </g>
    <g stroke="#c5dcd2" strokeWidth="1.5" fill="none">
      <path d="M64 105v14m-7-7h14 M364 66v18m-9-9h18 M337 207v10m-5-5h10" />
    </g>
    <path d="M92 83 Q158 62 220 107 Q282 62 348 83 L365 187 Q285 171 220 207 Q155 171 75 187Z"
      fill="#1d4c49" stroke="#81a99d" strokeWidth="2" />
    <path d="M95 74 Q160 55 220 101 L220 194 Q159 152 80 173Z" fill="url(#pageGlow)" stroke="#e7e7d3" />
    <path d="M220 101 Q280 55 345 74 L360 173 Q281 152 220 194Z" fill="#dce4ce" stroke="#e7e7d3" />
    <g fill="none" stroke="#73988b" strokeWidth="2" opacity=".8">
      <path d="M107 94 Q156 85 201 113 M104 105 Q154 96 201 124 M101 117 Q151 108 201 136 M98 129 Q148 119 201 148 M95 141 Q147 132 190 155" />
      <path d="M239 114 Q284 86 333 95 M239 125 Q286 98 336 106 M239 137 Q288 110 338 118 M239 149 Q291 122 341 130 M250 156 Q295 133 344 142" />
    </g>
    <circle cx="54" cy="169" r="3" fill="#e9cc8c" /><circle cx="385" cy="115" r="3" fill="#e9cc8c" />
  </svg>
}

function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [register, setRegister] = useState(false)
  const [setup, setSetup] = useState(false)
  const [setupAvailable, setSetupAvailable] = useState(false)
  useEffect(() => {
    api<{ available: boolean }>('setup/status').then(result => setSetupAvailable(result.available)).catch(() => {})
  }, [])
  return <main className="login">
    <div className="loginStory">
      <Brand />
      <div className="loginStoryContent"><span className="eyebrow">CREATIVE WORKSPACE</span>
        <h2>让每一个故事<br />都有自己的世界</h2>
        <p>在同一个工作台里整理文稿、构建设定，陪伴长篇创作的每一步。</p>
        <StudioArtwork />
      </div>
      <small>小说 · 影视 · 游戏叙事</small>
    </div>
    <section>
      <span className="eyebrow">NARRATIVE STUDIO</span>
      <h1>{setup ? '设置工作室管理员' : register ? '创建账户' : '登录工作室'}</h1>
      <p className="subtle">{setup ? '使用安装时生成的初始化令牌创建或提升管理员账户。' : register ? '创建账户，开启你的私人创作空间。' : '欢迎回来，继续你的创作。'}</p>
      <Form key={String(register) + String(setup)} action={setup ? '创建管理员并登录' : register ? '注册并登录' : '登录'} submit={async values => {
        onLogin(await api<User>(setup ? 'setup/admin' : 'auth/' + (register ? 'register' : 'login'), 'POST', Object.fromEntries(values)))
      }}>
        <label>用户名<input name="username" required minLength={2} maxLength={64} autoComplete="username" /></label>
        <label>密码<input name="password" type="password" required minLength={10} maxLength={128}
          autoComplete={register || setup ? 'new-password' : 'current-password'} placeholder="至少 10 个字符" /></label>
        {setup && <label>初始化令牌<input name="token" type="password" required minLength={64} maxLength={64} autoComplete="off" /></label>}
      </Form>
      {setup ? <button onClick={() => setSetup(false)}>返回登录</button> : <>
        <button onClick={() => setRegister(!register)}>{register ? '已有账户，登录' : '注册新账户'}</button>
        {setupAvailable && !register && <button onClick={() => setSetup(true)}>初次设置管理员</button>}
      </>}
    </section>
  </main>
}

type Edit = { kind: 'work'; item?: Work } | { kind: 'volume'; item?: Volume } | { kind: 'chapter'; item?: Chapter }

function Details({ edit, volumes, path, close, save, remove }: {
  edit: Edit; volumes: Volume[]; path: string; close: () => void; save: (item: Work | Chapter) => void
  remove?: () => void
}) {
  const { kind, item } = edit
  const title = { work: '作品', volume: '分卷', chapter: '章节' }[kind]
  const endpoint = kind === 'work' ? 'works' : path + '/' + kind + 's'
  return <Dialog title={(item ? '编辑' : '新建') + title} close={close}>
    <Form submit={async values => {
      const body: Record<string, unknown> = Object.fromEntries(values)
      if (item) body.version = item.version
      if (kind === 'chapter') {
        body.volume_id = Number(values.get('volume_id')) || null
        if (edit.item) body.content = edit.item.content
      }
      if (kind !== 'work' && item) body.position = Number(values.get('position'))
      save(await api<Work | Chapter>(endpoint + (item ? '/' + item.id : ''), item ? 'PUT' : 'POST', body))
    }}>
      <Field name="title" label={title + '名称'} required value={item?.title} />
      {edit.kind === 'chapter' && <label>所属分卷<select name="volume_id" defaultValue={edit.item?.volume_id ?? ''}>
        <option value="">未分卷</option>
        {volumes.map(v => <option key={v.id} value={v.id}>{v.title}</option>)}
      </select></label>}
      {edit.kind !== 'work' && edit.item && <label>顺序<input name="position" type="number" min={0} required defaultValue={edit.item.position} /></label>}
      <Field name="outline" label="大纲" multiline value={item?.outline} />
    </Form>
    {kind === 'work' && item && <Readers path={path} />}
    {remove && <button className="danger" onClick={remove}><Trash2 />删除{title}</button>}
  </Dialog>
}

function Readers({ path }: { path: string }) {
  const [readers, setReaders] = useState<User[]>([])
  const [error, setError] = useState('')
  const endpoint = path + '/readers'
  useEffect(() => { api<User[]>(endpoint).then(setReaders).catch(e => setError(message(e))) }, [endpoint])
  return <>
    <h3>只读授权</h3>
    <Form action="授权阅读" submit={async values => {
      const user = await api<User>(endpoint, 'POST', { username: values.get('username') })
      setReaders(list => [...list.filter(r => r.id !== user.id), user])
    }}>
      <Field label="读者用户名" name="username" required />
    </Form>
    {readers.map(reader => <header key={reader.id}>{reader.username}<button onClick={async () => {
      try {
        await api(endpoint + '/' + reader.id, 'DELETE')
        setReaders(list => list.filter(r => r.id !== reader.id))
      } catch (e) { setError(message(e)) }
    }}>撤销授权</button></header>)}
    {error && <p role="alert">{error}</p>}
  </>
}

function Library({ open }: { open: (work: Work) => void }) {
  const [works, setWorks] = useState<Work[]>([])
  const [error, setError] = useState('')
  const [create, setCreate] = useState(false)
  useEffect(() => { api<Work[]>('works').then(setWorks).catch(e => setError(message(e))) }, [])
  return <main className="library">
    <header className="libraryHead"><div><span className="eyebrow">WORKSPACE</span><h1>我的作品</h1>
      <p className="subtle">管理你的故事项目，从文稿到世界设定。</p></div>
      <button className="primary" onClick={() => setCreate(true)}><Plus />新建作品</button></header>
    {error && <p role="alert">{error}</p>}
    <div className="shelf">
      {works.map(work => <button key={work.id} className={'workCard cover' + work.id % 4} onClick={() => open(work)}>
        <div className="workCover"><BookText /><span>STORY PROJECT</span></div>
        <div className="workCardBody"><strong>{work.title}{!work.is_owner && " · 只读"}</strong>
          <span>{work.outline || '暂无大纲'}</span><small>进入工作台 <ArrowUpRight /></small></div>
      </button>)}
    </div>
    {!error && !works.length && <p>创建作品后即可编写章节、整理世界设定。</p>}
    {create && <Details edit={{ kind: 'work' }} path="" volumes={[]} close={() => setCreate(false)} save={item => { if ('is_owner' in item) open(item) }} />}
  </main>
}

type Tab = 'write' | 'world' | 'ai' | 'stats'
function Studio({ initial, leave, userId, openSettings, settingsEpoch }: {
  initial: Work; leave: () => void; userId: number; openSettings?: () => void; settingsEpoch: number
}) {
  const [work, setWork] = useState(initial)
  const readonly = !work.is_owner
  const path = 'works/' + work.id
  const [volumes, setVolumes] = useState<Volume[]>([])
  const [chapters, setChapters] = useState<ChapterSummary[]>([])
  const [chapter, setChapter] = useState<Chapter>()
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<ChapterSummary[]>([])
  const [tab, setTab] = useState<Tab>('write')
  const [reviewSelection, setReviewSelection] = useState('')
  const [quickRole, setQuickRole] = useState<QuickRole>()
  const [memoryText, setMemoryText] = useState('')
  const [assistantOpen, setAssistantOpen] = useState(false)
  const [assistantMounted, setAssistantMounted] = useState(false)
  const [assistantLaunch, setAssistantLaunch] = useState(0)
  const [assistantWidth, setAssistantWidth] = useState(() => {
    const value = Number(readSetting('narrative:assistant-width:' + userId))
    return value ? clampSidebar(value) : 360
  })
  const [assistantPrompt, setAssistantPrompt] = useState('')
  const [editorEpoch, setEditorEpoch] = useState(0)
  const [edit, setEdit] = useState<Edit>()
  const [importing, setImporting] = useState(false)
  const [menu, setMenu] = useState(false)
  const [sorting, setSorting] = useState(false)
  const dragged = useRef<number | undefined>(undefined)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const editor = useRef<EditorHandle>(null)
  const revision = useRef(0)
  const selectionRevision = useRef(0)
  function showChapter(item: Chapter) {
    setChapter(item)
    writeSetting(chapterKey(userId, work.id), String(item.id))
  }

  async function reload() {
    const request = ++revision.current
    const [v, c] = await Promise.all([api<Volume[]>(path + '/volumes'), api<ChapterSummary[]>(path + '/chapters')])
    if (request === revision.current) {
      setVolumes(v)
      setChapters(c)
    }
  }
  useEffect(() => { reload().catch(e => setError(message(e))) }, [path])
  useEffect(() => {
    const id = Number(readSetting(chapterKey(userId, work.id)))
    const request = ++selectionRevision.current
    let active = true
    if (Number.isSafeInteger(id) && id > 0) {
      api<Chapter>(path + '/chapters/' + id).then(item => {
        if (active && request === selectionRevision.current) showChapter(item)
      }).catch(() => { if (active) writeSetting(chapterKey(userId, work.id), null) })
    }
    return () => { active = false }
  }, [path, userId])
  useEffect(() => {
    if (!query.trim()) return
    let active = true
    const timer = setTimeout(() => {
      api<ChapterSummary[]>(path + '/chapters?q=' + encodeURIComponent(query.trim()))
        .then(items => { if (active) setResults(items) })
        .catch(e => { if (active) setError(message(e)) })
    }, 250)
    return () => { active = false; clearTimeout(timer) }
  }, [query, path, chapters])

  async function navigate(action: () => void | Promise<void>) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      if (editor.current && !await editor.current.flush()) return
      await action()
      setMenu(false)
    } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }
  function openAssistant(role?: QuickRole, selection = '', memory = '', prompt = '') {
    setQuickRole(role)
    setReviewSelection(selection)
    setMemoryText(memory)
    setAssistantPrompt(prompt)
    setAssistantLaunch(n => n + 1)
    setAssistantMounted(true)
    setAssistantOpen(true)
  }
  async function prepareEditor() {
    return editor.current ? await editor.current.flush() : true
  }
  async function guardEditor(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    try {
      if (await prepareEditor()) await action()
    } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }
  async function assistantUpdated(id: number) {
    if (id === chapter?.id) {
      setChapter(await api<Chapter>(path + '/chapters/' + id))
      setEditorEpoch(n => n + 1)
    }
    await reload()
  }
  async function select(id: number) {
    const request = ++selectionRevision.current
    const item = await api<Chapter>(path + '/chapters/' + id)
    if (request !== selectionRevision.current) return
    showChapter(item)
    setTab('write')
    setReviewSelection('')
    setMemoryText('')
    setQuickRole(undefined)
  }
  async function remove(kind: 'work' | 'volume' | 'chapter', item: Work | ChapterSummary) {
    if (!confirm('确认永久删除「' + item.title + '」？')) return
    await api(kind === 'work' ? path : path + '/' + kind + 's/' + item.id, 'DELETE')
    if (kind === 'work') return leave()
    if (kind === 'chapter' && item.id === chapter?.id) {
      setChapter(undefined)
      writeSetting(chapterKey(userId, work.id), null)
    }
    setQuery('')
    await reload()
  }
  async function reorder(from: number, to: number) {
    if (from === to) return
    await navigate(async () => {
      const fresh = await api<ChapterSummary[]>(path + '/chapters')
      const source = fresh.find(c => c.id === from)
      const target = fresh.find(c => c.id === to)
      if (!source || !target || source.volume_id !== target.volume_id) throw new Error('只能在同一分卷内排序')
      const group = fresh.filter(c => c.volume_id === source.volume_id)
      const index = group.findIndex(c => c.id === from)
      const targetIndex = group.findIndex(c => c.id === to)
      const [item] = group.splice(index, 1)
      group.splice(targetIndex, 0, item)
      let next = 0
      const order = fresh.map(c => c.volume_id === source.volume_id ? group[next++].id : c.id)
      await api(path + '/chapters/reorder', 'POST', { order, versions: Object.fromEntries(fresh.map(c => [c.id, c.version])) })
      await reload()
      if (chapter) showChapter(await api<Chapter>(path + '/chapters/' + chapter.id))
    })
  }
  function chapterList(items: ChapterSummary[]) {
    return items.map((c, index) => <div key={c.id} className="chapterLine"
      draggable={sorting && !query.trim()} onDragStart={() => { dragged.current = c.id }}
      onDragOver={e => { if (sorting) e.preventDefault() }}
      onDrop={e => { e.preventDefault(); if (dragged.current) void reorder(dragged.current, c.id); dragged.current = undefined }}>
      {sorting && !query.trim() && <GripVertical className="dragHandle" />}
      <button className={'chapterRow ' + (c.id === chapter?.id && tab === 'write' ? 'active' : '')}
      onClick={() => navigate(() => select(c.id))}>
      <span>{c.title}</span><small>{c.word_count}</small>
      </button>
      {sorting && !query.trim() && <div className="sortControls">
        <button aria-label={'上移 ' + c.title} disabled={!index} onClick={() => void reorder(c.id, items[index - 1].id)}><ArrowUp /></button>
        <button aria-label={'下移 ' + c.title} disabled={index === items.length - 1} onClick={() => void reorder(c.id, items[index + 1].id)}><ArrowDown /></button>
      </div>}
    </div>)
  }
  const tools: [Tab, ReactNode, string][] = [
    ['write', <BookOpen />, '文稿'], ['world', <Network />, '世界与剧情'], ['ai', <Sparkles />, '创作助手'],
    ['stats', <BarChart3 />, '统计'],
  ]
  return <div className="studio">
    <header className="studioHead">
      <button className="mobile" aria-label="目录" onClick={() => setMenu(!menu)}><Menu /></button>
      <span className="studioMark" aria-hidden="true"><BookOpen /></span>
      <button className="backLibrary" disabled={busy} onClick={() => navigate(leave)} title="返回作品库"><ArrowLeft />作品库</button>
      <ChevronRight className="breadcrumbDivider" />
      {readonly ? <span className="workTitle">{work.title} · 只读</span> : <button className="workTitle" disabled={busy} onClick={() => navigate(() => setEdit({ kind: 'work', item: work }))}>
        {work.title}<Pencil />
      </button>}
      <nav>{tools.filter(([key]) => !readonly || key !== 'ai').map(([key, icon, name]) => <button key={key} disabled={busy} className={key === tab ? 'active' : ''}
        onClick={() => navigate(() => { setReviewSelection(''); setMemoryText(''); setQuickRole(undefined); setTab(key) })}>{icon}{name}</button>)}</nav>
      {openSettings && <button title="模型配置" aria-label="模型配置" onClick={openSettings}><Settings /></button>}
    </header>
    {error && <div className="notice" role="alert">{error}<button onClick={() => setError('')}><X /></button></div>}
    <div className="workspace" inert={busy}>
      {menu && <button aria-label="收起目录" className="shade" onClick={() => setMenu(false)} />}
      <aside className={'outline ' + (menu ? 'open' : '')}>
        <header><strong>章节目录</strong>
          {!readonly && <><button title="章节排序" aria-pressed={sorting} onClick={() => setSorting(!sorting)}><ListOrdered /></button>
          <button title="新建分卷" onClick={() => navigate(() => setEdit({ kind: 'volume' }))}><FolderPlus /></button>
          <button title="导入文稿" onClick={() => navigate(() => setImporting(true))}><Upload /></button>
          <button title="新建章节" onClick={() => navigate(() => setEdit({ kind: 'chapter' }))}><FilePlus /></button></>}
        </header>
        <label className="search"><Search /><input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="搜索章节与正文" /></label>
        <div className="tree">
          {query.trim() ? chapterList(results) : <>
            {volumes.map(v => <details key={v.id} open>
              <summary>{v.title}{!readonly && <button aria-label="编辑分卷" onClick={e => {
                e.preventDefault()
                navigate(() => setEdit({ kind: 'volume', item: v }))
              }}><Pencil /></button>}</summary>
              {chapterList(chapters.filter(c => c.volume_id === v.id))}
            </details>)}
            {chapterList(chapters.filter(c => c.volume_id === null))}
          </>}
        </div>
        <footer>{chapters.length} 章 · {chapters.reduce((sum, c) => sum + c.word_count, 0).toLocaleString()} 字</footer>
      </aside>
      <main className="page">
        <Suspense fallback={<div className="empty">正在加载…</div>}>
        {tab === 'write' && (chapter ? <div className="writingWorkspace"><Manuscript readonly={readonly} userId={userId} workId={work.id} key={chapter.id + ':' + editorEpoch} ref={editor} initial={chapter} path={path}
          assistantOpen={assistantOpen}
          toggleAssistant={() => {
            if (assistantOpen) setAssistantOpen(false)
            else { setAssistantMounted(true); setAssistantOpen(true) }
          }}
          review={(selection, polish) => navigate(() => openAssistant(undefined, selection, '',
            polish ? '润色选区，保留原意和人物语气。' : ''))}
          remember={selection => navigate(() => openAssistant(undefined, '', selection))}
          assist={role => navigate(() => openAssistant(role))}
          changed={item => {
            setChapter(item)
            setChapters(list => list.map(c => c.id === item.id ? item : c))
          }}
          edit={() => navigate(() => setEdit({ kind: 'chapter', item: editor.current?.current() }))}
          remove={item => navigate(() => remove('chapter', item))} />
          {!readonly && assistantMounted && <aside className="assistantSidebar" hidden={!assistantOpen} aria-label="创作助手侧边栏"
            style={{ '--assistant-width': assistantWidth + 'px' } as CSSProperties}>
            <SidebarResizer width={assistantWidth} change={setAssistantWidth} commit={width => {
              setAssistantWidth(width); writeSetting('narrative:assistant-width:' + userId, String(width))
            }} />
            <header><strong><Sparkles />创作助手</strong>
              <button aria-label="收起助手侧边栏" onClick={() => setAssistantOpen(false)}><X /></button></header>
            <div className="assistantSidebarBody">
              <Assistant key={assistantLaunch} compact path={path} chapter={chapter} chapters={chapters}
                openSettings={openSettings} settingsEpoch={settingsEpoch}
                reviewSelection={reviewSelection} quickRole={quickRole} memoryText={memoryText} initialPrompt={assistantPrompt}
                prepare={prepareEditor} guard={guardEditor} updated={assistantUpdated}
                openChapter={id => navigate(() => select(id))} />
            </div>
          </aside>}
          </div> :
          <div className="empty"><BookOpen /><h2>{readonly ? "选择章节阅读" : "选择章节开始创作"}</h2>
            {!readonly && <button className="primary" onClick={() => setEdit({ kind: 'chapter' })}><Plus />新建章节</button>}
          </div>)}
        {tab === 'world' && <World readonly={readonly} path={path} chapters={chapters} openChapter={id => navigate(() => select(id))} />}
        {tab === 'stats' && <Statistics path={path} userId={userId} workId={work.id} />}
        {tab === 'ai' && <Assistant path={path} chapter={chapter} chapters={chapters} reviewSelection={reviewSelection} quickRole={quickRole} memoryText={memoryText}
          openSettings={openSettings} settingsEpoch={settingsEpoch}
          openChapter={id => navigate(() => select(id))}
          updated={assistantUpdated} />}
        </Suspense>
      </main>
    </div>
    {edit && <Details edit={edit} path={path} volumes={volumes} close={() => setEdit(undefined)}
      remove={edit.item && edit.kind !== 'chapter' ? () => navigate(async () => {
        await remove(edit.kind, edit.item!)
        setEdit(undefined)
      }) : undefined} save={item => {
      setEdit(undefined)
      if (edit.kind === 'work' && 'is_owner' in item) setWork(item)
      else {
        if ('content' in item) {
          showChapter(item)
          setTab('write')
        }
        setQuery('')
        reload().catch(e => setError(message(e)))
      }
    }} />}
    {importing && <Dialog title="导入为新章节" close={() => setImporting(false)}>
      <Form action="导入" submit={async form => {
        if (!form.get('volume_id')) form.delete('volume_id')
        const item = await api<Chapter>(path + '/import', 'POST', form)
        setImporting(false)
        setQuery('')
        setTab('write')
        showChapter(item)
        await reload()
      }}>
        <label>Markdown 或 DOCX<input name="file" type="file" accept=".md,.docx" required /></label>
        <label>所属分卷<select name="volume_id"><option value="">未分卷</option>
          {volumes.map(v => <option key={v.id} value={v.id}>{v.title}</option>)}
        </select></label>
      </Form>
    </Dialog>}
  </div>
}

function App() {
  const [user, setUser] = useState<User | null>()
  const [work, setWork] = useState<Work>()
  const [error, setError] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsEpoch, setSettingsEpoch] = useState(0)
  useEffect(() => {
    api<User>('auth/me').then(async current => {
      const id = Number(readSetting(workspaceKey(current.id)))
      if (Number.isSafeInteger(id) && id > 0) {
        try { setWork(await api<Work>('works/' + id)) }
        catch { writeSetting(workspaceKey(current.id), null) }
      }
      setUser(current)
    }).catch(e => {
      if (e instanceof ApiError && e.status === 401) setUser(null)
      else setError(message(e))
    })
  }, [])
  if (error) return <div className="empty"><p role="alert">{error}</p><button onClick={() => location.reload()}>重试</button></div>
  if (user === undefined) return <div className="empty">正在连接工作室…</div>
  if (!user) return <Login onLogin={setUser} />
  const openSettings = user.is_admin ? () => setSettingsOpen(true) : undefined
  const settings = settingsOpen && user.is_admin && <ModelSettings close={() => setSettingsOpen(false)}
    saved={() => setSettingsEpoch(value => value + 1)} />
  if (work && user) return <><Studio initial={work} userId={user.id} openSettings={openSettings} settingsEpoch={settingsEpoch} leave={() => {
    writeSetting(workspaceKey(user.id), null)
    setWork(undefined)
  }} />{settings}</>
  return <>
    <header className="top"><Brand /><span>{user.username}</span>
      {openSettings && <button onClick={openSettings}><Settings />模型配置</button>}
      <button onClick={() => api('auth/logout', 'POST').then(() => setUser(null)).catch(e => setError(message(e)))}><LogOut />退出</button>
    </header>
    <Library open={item => {
      writeSetting(workspaceKey(user.id), String(item.id))
      setWork(item)
    }} />
    {settings}
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
