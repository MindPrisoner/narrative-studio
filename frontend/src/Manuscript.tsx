import { useEffect, useImperativeHandle, useRef, useState, type Ref } from 'react'
import { EditorContent, useEditor, useEditorState } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import {
  Bold, FileText, Download, Focus, Heading2, History, Italic, List, ListOrdered, MessageSquare,
  MoreHorizontal, Pencil, Quote, Redo2, Strikethrough, Trash2, Underline, Undo2, X,
  Search, Save, Sparkles,
} from 'lucide-react'
import { api, ApiError, date, message, url, type Chapter, type Comment, type Version } from './api'
import { Field, Form } from './common'
import { draftPrefix, draftText, findDraft, writeSetting, type LocalDraft } from './storage'

export interface EditorHandle { flush: () => Promise<boolean>; current: () => Chapter }
export type QuickRole = 'writer' | 'plot' | 'character' | 'consistency'
type Props = {
  readonly: boolean; initial: Chapter; path: string; changed: (chapter: Chapter) => void
  edit: (chapter: Chapter) => void; remove: (chapter: Chapter) => void
  review: (selection: string, polish?: boolean) => void
  remember: (selection: string) => void
  assist: (role: QuickRole) => void
  toggleAssistant: () => void; assistantOpen: boolean
  ref: Ref<EditorHandle>; userId: number; workId: number
}

function HistoryPanel({ path, current, restore, readonly }: {
  readonly: boolean; path: string; current: Chapter; restore: (version: number) => Promise<void>
}) {
  const [versions, setVersions] = useState<Version[]>([])
  const [preview, setPreview] = useState<Chapter>()
  const [error, setError] = useState('')
  const [showAuto, setShowAuto] = useState(false)
  const editor = useEditor({ extensions: [StarterKit], editable: false })
  useEffect(() => {
    api<Version[]>(path + '/versions').then(setVersions).catch(e => setError(message(e)))
  }, [path, current.version])
  return <>
    {error && <p role="alert">{error}</p>}
    {preview ? <>
      <button onClick={() => setPreview(undefined)}>返回版本列表</button>
      <h3>{preview.title} · 版本 {preview.version}</h3>
      <p>{preview.outline}</p>
      <EditorContent editor={editor} />
      {!readonly && <button className="primary" disabled={preview.version === current.version} onClick={() => {
        if (confirm('恢复这个版本并保留当前版本？')) restore(preview.version).catch(e => setError(message(e)))
      }}>恢复此版本</button>}
    </> : <>
      <label className="check"><input type="checkbox" checked={showAuto} onChange={e => setShowAuto(e.target.checked)} />显示自动保存记录</label>
      {versions.filter(v => showAuto || v.save_kind !== 'auto' || v.version === current.version).map(v => <button className="history" key={v.version} onClick={async () => {
      try {
        const item = await api<Chapter>(path + '/versions/' + v.version)
        editor.commands.setContent(item.content)
        setPreview(item)
      } catch (e) { setError(message(e)) }
    }}>
      <strong>版本 {v.version} {v.version === current.version && '· 当前'} {v.save_kind === 'auto' && '· 自动保存'} {v.generated_by_run_id && '· AI 辅助'}</strong>
      <span>{v.title} · {v.word_count} 字</span><small>{date(v.created_at)}</small>
    </button>)}</>}
  </>
}

function Comments({ path, chapter, quote, readonly }: { readonly: boolean; path: string; chapter: Chapter; quote: string }) {
  const [comments, setComments] = useState<Comment[]>([])
  const [error, setError] = useState('')
  const [selection, setSelection] = useState(quote)
  useEffect(() => {
    api<Comment[]>(path + '/comments').then(setComments).catch(e => setError(message(e)))
  }, [path])
  async function update(comment: Comment, remove = false) {
    const key = path + '/comments/' + comment.id
    try {
      if (remove) {
        if (!confirm('删除这条批注？')) return
        await api(key, 'DELETE')
        setComments(items => items.filter(c => c.id !== comment.id))
      } else {
        const item = await api<Comment>(key, 'PUT', { resolved: !comment.resolved })
        setComments(items => items.map(c => c.id === item.id ? item : c))
      }
    } catch (e) { setError(message(e)) }
  }
  return <>
    {!readonly && <Form action="添加批注" submit={async values => {
      const comment = await api<Comment>(path + '/comments', 'POST', {
        version: chapter.version, quote: selection, text: values.get('text'),
      })
      setComments(items => [comment, ...items])
      setSelection('')
    }}>
      {selection && <blockquote>{selection}<button type="button" aria-label="取消引用" onClick={() => setSelection('')}><X /></button></blockquote>}
      <Field label="批注内容" name="text" multiline required />
    </Form>}
    {error && <p role="alert">{error}</p>}
    {comments.map(c => <article key={c.id} className="comment">
      <small>版本 {c.version} · {date(c.created_at)}</small>
      {c.quote && <blockquote>{c.quote}</blockquote>}
      <p>{c.text}</p>
      {readonly ? <small>{c.resolved ? "已解决" : "未解决"}</small> : <><button onClick={() => update(c)}>{c.resolved ? '重新打开' : '标为已解决'}</button>
      <button title="删除批注" onClick={() => update(c, true)}><Trash2 /></button></>}
    </article>)}
  </>
}

export function Manuscript({ initial, path, changed, edit, remove, review, remember, assist, ref, readonly, userId, workId,
  toggleAssistant, assistantOpen }: Props) {
  const endpoint = path + '/chapters/' + initial.id
  const [panel, setPanel] = useState<'history' | 'comments'>()
  const [quote, setQuote] = useState('')
  const [status, setStatus] = useState('已保存')
  const [error, setError] = useState('')
  const timer = useRef<number>(undefined)
  const current = useRef(initial)
  const dirty = useRef(false)
  const saving = useRef<Promise<boolean> | null>(null)
  const prefix = draftPrefix(userId, workId, initial.id)
  const ownKey = useRef(prefix + crypto.randomUUID())
  const recoveredKey = useRef<string | undefined>(undefined)
  const [recovery, setRecovery] = useState<LocalDraft | undefined>(() => readonly ? undefined : findDraft(prefix))
  const recoveryRef = useRef(recovery)
  const [storageWarning, setStorageWarning] = useState(false)
  const [focusMode, setFocusMode] = useState(false)
  const [findOpen, setFindOpen] = useState(false)
  const [findText, setFindText] = useState('')
  const [replacement, setReplacement] = useState('')
  const [matchInfo, setMatchInfo] = useState('')
  const [selectionBar, setSelectionBar] = useState<{ x: number; y: number; text: string }>()
  const selectionToolbar = useRef<HTMLDivElement>(null)

  function persist() {
    if (readonly) return
    const ok = writeSetting(ownKey.current, JSON.stringify({
      version: current.current.version, content: editor.getJSON(), updated: Date.now(),
    }))
    setStorageWarning(!ok)
  }
  function clearDraft() {
    writeSetting(ownKey.current, null)
    if (recoveredKey.current) writeSetting(recoveredKey.current, null)
    recoveredKey.current = undefined
  }
  function resolveRecovery(restore: boolean) {
    const draft = recoveryRef.current
    if (!draft) return
    if (restore) {
      if (draft.version !== current.current.version) return
      try {
        editor.commands.setContent(draft.content, { emitUpdate: false })
        recoveredKey.current = draft.key
        dirty.current = true
        setStatus('待保存')
        persist()
      } catch { setError('无法载入此草稿，请先复制草稿内容。'); return }
    } else writeSetting(draft.key, null)
    const next = restore ? undefined : findDraft(prefix)
    recoveryRef.current = next
    setRecovery(next)
    editor.setEditable(!readonly && !next, false)
    if (restore) timer.current = window.setTimeout(flush, 900)
  }
  const editor = useEditor({
    extensions: [StarterKit.configure({ code: false, codeBlock: false, link: false })],
    content: initial.content,
    editable: !readonly,
    editorProps: { attributes: { 'aria-label': '章节正文', role: 'textbox' } },
    onUpdate: () => {
      dirty.current = true
      persist()
      setStatus('待保存')
      clearTimeout(timer.current)
      timer.current = window.setTimeout(flush, 900)
    },
  })
  useEffect(() => { editor.setEditable(!readonly && !recovery, false) }, [editor, readonly, recovery])
  useEffect(() => {
    if (readonly || recovery) return
    let frame = 0
    function position() {
      if (!editor.isFocused && !selectionToolbar.current?.contains(document.activeElement)) {
        setSelectionBar(undefined); return
      }
      const { from, to, empty } = editor.state.selection
      const text = editor.state.doc.textBetween(from, to, '\n')
      if (empty || !text.trim() || text.length > 6000) { setSelectionBar(undefined); return }
      try {
        const coords = editor.view.coordsAtPos(from)
        const paper = editor.view.dom.closest('.paper')?.getBoundingClientRect()
        if (!paper || coords.bottom < paper.top || coords.top > paper.bottom) {
          setSelectionBar(undefined); return
        }
        setSelectionBar({
          x: Math.max(8, Math.min(window.innerWidth - 270, coords.left)),
          y: Math.max(paper.top + 4, coords.top - 43),
          text,
        })
      } catch { setSelectionBar(undefined) }
    }
    function schedule() { cancelAnimationFrame(frame); frame = requestAnimationFrame(position) }
    editor.on('selectionUpdate', schedule).on('focus', schedule).on('blur', schedule)
    window.addEventListener('scroll', schedule, true)
    window.addEventListener('resize', schedule)
    return () => {
      cancelAnimationFrame(frame)
      editor.off('selectionUpdate', schedule).off('focus', schedule).off('blur', schedule)
      window.removeEventListener('scroll', schedule, true)
      window.removeEventListener('resize', schedule)
    }
  }, [editor, readonly, recovery])
  const marks = useEditorState({
    editor,
    selector: ({ editor }) => ['bold', 'italic', 'underline', 'strike', 'heading', 'blockquote', 'bulletList', 'orderedList'].map(key => editor.isActive(key)),
  })

  useEffect(() => {
    if (initial === current.current) return
    current.current = initial
    editor.commands.setContent(initial.content, { emitUpdate: false })
    dirty.current = false
    setError('')
    setStatus('已保存')
  }, [initial, editor])
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty.current || saving.current) event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      clearTimeout(timer.current)
      window.removeEventListener('beforeunload', warn)
    }
  }, [])

  async function flush(): Promise<boolean> {
    clearTimeout(timer.current)
    if (recoveryRef.current) return false
    if (saving.current && !await saving.current) return false
    if (!dirty.current) return true
    dirty.current = false
    setStatus('保存中…')
    const { title, volume_id, position, outline, version } = current.current
    saving.current = api<Chapter>(endpoint, 'PUT', {
      title, volume_id, position, outline, version, content: editor.getJSON(), save_kind: 'auto',
    }).then(item => {
      current.current = item
      if (dirty.current) persist()
      else clearDraft()
      changed(item)
      setError('')
      setStatus(dirty.current ? '待保存' : '已保存')
      return true
    }).catch(e => {
      dirty.current = true
      setStatus('保存失败')
      setError(e instanceof ApiError && e.status === 409 ? '另一处已修改此章节。请复制本地内容，再重新载入。' : message(e))
      return false
    }).finally(() => { saving.current = null })
    return await saving.current && (!dirty.current || await flush())
  }
  async function checkpoint() {
    if (readonly || !await flush()) return
    try {
      await api(endpoint + '/checkpoint', 'POST', { version: current.current.version })
      setStatus('版本已记录')
    } catch (e) { setError(message(e)) }
  }
  function matches() {
    const found: { from: number; to: number }[] = []
    if (!findText) return found
    editor.state.doc.descendants((block, pos) => {
      if (!block.isTextblock) return true
      let text = ''
      const positions: number[] = []
      block.descendants((node, offset) => {
        if (node.isText && node.text) {
          text += node.text
          for (let i = 0; i < node.text.length; i++) positions.push(pos + 1 + offset + i)
        } else if (node.type.name === 'hardBreak') {
          text += '\n'
          positions.push(pos + 1 + offset)
        }
      })
      for (let start = text.indexOf(findText); start !== -1; start = text.indexOf(findText, start + findText.length)) {
        found.push({ from: positions[start], to: positions[start + findText.length - 1] + 1 })
      }
      return false
    })
    return found
  }
  function findNext() {
    const found = matches()
    if (!found.length) { setMatchInfo('没有匹配内容'); return }
    const index = found.findIndex(match => match.from >= editor.state.selection.to)
    const match = found[index < 0 ? 0 : index]
    editor.chain().focus().setTextSelection(match).scrollIntoView().run()
    setMatchInfo(`第 ${(index < 0 ? 0 : index) + 1} / ${found.length} 处`)
  }
  function replaceMatches(all: boolean) {
    if (readonly) return
    const found = matches()
    const selection = editor.state.selection
    const chosen = all ? found : found.filter(match => match.from === selection.from && match.to === selection.to)
    if (!chosen.length) { findNext(); return }
    let transaction = editor.state.tr
    for (const match of [...chosen].reverse()) transaction = transaction.insertText(replacement, match.from, match.to)
    editor.view.dispatch(transaction)
    setMatchInfo(`已替换 ${chosen.length} 处`)
  }
  useEffect(() => {
    function shortcuts(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f') {
        event.preventDefault(); setFindOpen(true)
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && !readonly) {
        event.preventDefault(); void checkpoint()
      }
      if (event.key === 'Escape') {
        if (findOpen) setFindOpen(false)
        else setFocusMode(false)
      }
    }
    window.addEventListener('keydown', shortcuts)
    return () => window.removeEventListener('keydown', shortcuts)
  })
  useImperativeHandle(ref, () => ({ flush, current: () => current.current }))
  async function openPanel(name: typeof panel) {
    const { from, to } = editor.state.selection
    setQuote(editor.state.doc.textBetween(from, to, '\n'))
    if (await flush()) setPanel(panel === name ? undefined : name)
  }
  const controls = [
    [Bold, '加粗', () => editor.chain().focus().toggleBold().run()],
    [Italic, '斜体', () => editor.chain().focus().toggleItalic().run()],
    [Underline, '下划线', () => editor.chain().focus().toggleUnderline().run()],
    [Strikethrough, '删除线', () => editor.chain().focus().toggleStrike().run()],
    [Heading2, '小标题', () => editor.chain().focus().toggleHeading({ level: 2 }).run()],
    [Quote, '引用', () => editor.chain().focus().toggleBlockquote().run()],
    [List, '无序列表', () => editor.chain().focus().toggleBulletList().run()],
    [ListOrdered, '有序列表', () => editor.chain().focus().toggleOrderedList().run()],
    [Undo2, '撤销', () => editor.chain().focus().undo().run()],
    [Redo2, '重做', () => editor.chain().focus().redo().run()],
  ] as const
  return <div className={'manuscript ' + (focusMode ? 'focusMode' : '')}>
    <div className="writing">
      <header className="toolbar">
        {!readonly && controls.map(([Icon, title, action], index) => <button title={title} key={title}
          className={marks[index] ? 'active' : ''} onClick={action}><Icon /></button>)}
        {!readonly && <button onMouseDown={e => e.preventDefault()} onClick={() => {
          const { from, to } = editor.state.selection
          const selection = editor.state.doc.textBetween(from, to, '\n')
          if (!selection || selection.length > 6000) {
            setError('请先选择不超过 6000 字的正文。')
            return
          }
          review(selection)
        }}>选区审稿</button>}
        {!readonly && <details className="actions">
          <summary><Sparkles />创作快捷</summary>
          <div>{([['writer', '续写本章'], ['plot', '规划剧情'], ['character', '分析人物'], ['consistency', '检查一致性']] as const)
            .map(([role, label]) => <button key={role} onClick={() => assist(role)}>{label}</button>)}
            <button onMouseDown={e => e.preventDefault()} onClick={() => {
              const { from, to } = editor.state.selection
              const text = editor.state.doc.textBetween(from, to, '\n')
              if (!text || text.length > 6000) { setError('请先选择不超过 6000 字的正文。'); return }
              remember(text)
            }}>选区记为长期记忆</button></div>
        </details>}
        <span className="spacer" />
        {!readonly && <button title={assistantOpen ? '收起创作助手' : '打开创作助手'} aria-label={assistantOpen ? '收起创作助手' : '打开创作助手'}
          aria-pressed={assistantOpen} onClick={toggleAssistant}><Sparkles /></button>}
        <button title="查找与替换" aria-pressed={findOpen} onClick={() => setFindOpen(!findOpen)}><Search /></button>
        {!readonly && <button title="记录版本" onClick={checkpoint}><Save /></button>}
        <button title={focusMode ? '退出专注模式' : '专注模式'} aria-pressed={focusMode} onClick={() => setFocusMode(!focusMode)}><Focus /></button>
        <button title="批注" onClick={() => openPanel('comments')}><MessageSquare /></button>
        <button title="版本历史" onClick={() => openPanel('history')}><History /></button>
        <details className="actions">
          <summary title="章节操作"><MoreHorizontal /></summary>
          <div>
            {!readonly && <button onClick={() => edit(current.current)}><Pencil />章节信息</button>}
            {['md', 'docx'].map(format => <a key={format} href={url(endpoint + '/export?format=' + format)}
              onClick={async e => {
                e.preventDefault()
                if (await flush()) location.assign(url(endpoint + '/export?format=' + format))
              }}><Download />导出 {format.toUpperCase()}</a>)}
            {!readonly && <button onClick={() => remove(current.current)}><Trash2 />删除章节</button>}
          </div>
        </details>
      </header>
      {recovery && <div className="draftRecovery" role="alert">
        <strong>发现此设备上的未完成草稿</strong>
        <p>{recovery.version === initial.version ? '可以恢复草稿，或保留服务器版本。' : '服务器版本已经变化。请复制草稿内容，在最新版本中手动合并。'}</p>
        <details><summary>查看本地草稿</summary>
          <textarea readOnly rows={5} value={draftText(recovery.content)} aria-label="本地草稿正文" />
          <details><summary>富文本数据</summary>
            <textarea readOnly rows={5} value={JSON.stringify(recovery.content, null, 2)} aria-label="本地草稿富文本数据" />
          </details>
        </details>
        <div className="filters">
          {recovery.version === initial.version && <button className="primary" onClick={() => resolveRecovery(true)}>恢复草稿</button>}
          <button onClick={() => {
            recoveryRef.current = undefined
            setRecovery(undefined)
            editor.setEditable(!readonly, false)
          }}>保留草稿，继续查看服务器版本</button>
          <button onClick={() => { if (confirm('删除这份本地草稿？')) resolveRecovery(false) }}>删除此草稿</button>
        </div>
      </div>}
      {storageWarning && <p className="notice" role="alert">本机草稿存储不可用，请保持页面开启并确认服务器保存成功。</p>}
      {findOpen && <div className="findPanel">
        <label>查找<input autoFocus value={findText} onChange={e => { setFindText(e.target.value); setMatchInfo('') }}
          onKeyDown={e => { if (e.key === 'Enter') findNext() }} /></label>
        {!readonly && <label>替换为<input value={replacement} onChange={e => setReplacement(e.target.value)} /></label>}
        <button onClick={findNext}>查找下一处</button>
        {!readonly && <><button onClick={() => replaceMatches(false)}>替换</button><button onClick={() => replaceMatches(true)}>全部替换</button></>}
        <small role="status">{matchInfo}</small><button aria-label="关闭查找" onClick={() => setFindOpen(false)}><X /></button>
      </div>}
      {error && <div className="notice" role="alert">{error}
        <button onClick={flush}>重试保存</button>
        <button onClick={() => {
          if (confirm('放弃当前未保存的修改并载入最新版本？')) {
            api<Chapter>(endpoint).then(changed).catch(e => setError(message(e)))
          }
        }}>重新载入</button>
      </div>}
      <div className="paper">
        <div className="paperSheet">
        <div className="paperLabel"><FileText /> <span>文稿编辑</span><i /> 章节正文</div>
        <h1 onClick={readonly ? undefined : () => edit(current.current)}>{initial.title}</h1>
        {initial.outline && <details className="chapterOutline"><summary>章节大纲</summary>{initial.outline}</details>}
        <EditorContent editor={editor} />
        </div>
      </div>
      {selectionBar && <div ref={selectionToolbar} className="selectionToolbar" role="toolbar" aria-label="选区创作工具"
        style={{ left: selectionBar.x, top: selectionBar.y }} onMouseDown={e => e.preventDefault()}
        onBlur={() => requestAnimationFrame(() => {
          if (!selectionToolbar.current?.contains(document.activeElement) && !editor.isFocused) setSelectionBar(undefined)
        })}>
        <button onClick={() => { setSelectionBar(undefined); review(selectionBar.text, true) }}>润色</button>
        <button onClick={() => { setSelectionBar(undefined); review(selectionBar.text) }}>审稿</button>
        <button onClick={() => { setSelectionBar(undefined); remember(selectionBar.text) }}>记为记忆</button>
      </div>}
      <footer><span>{initial.word_count} 字 · 版本 {initial.version}</span>
        {readonly ? "只读" : <button onClick={flush}>{status}</button>}
      </footer>
    </div>
    {panel && <aside className="review">
      <header><strong>{panel === 'history' ? '版本历史' : '批注'}</strong>
        <button aria-label="关闭侧栏" onClick={() => setPanel(undefined)}><X /></button>
      </header>
    {panel === 'history' ? <HistoryPanel readonly={readonly} path={endpoint} current={initial} restore={async version => {
        editor.setEditable(false, false)
        try {
          if (!await flush()) return
          changed(await api<Chapter>(endpoint + '/versions/' + version + '/restore', 'POST', { version: current.current.version }))
          setPanel(undefined)
        } finally {
          editor.setEditable(true, false)
        }
      }} /> : <Comments readonly={readonly} path={endpoint} chapter={initial} quote={quote} />}
    </aside>}
  </div>
}
