import { useEffect, useRef, useState } from 'react'
import cytoscape from 'cytoscape'
import { Plus, Trash2 } from 'lucide-react'
import { api, kinds, message, type ChapterSummary, type Entry, type Kind, type Relation } from './api'
import { Dialog, Field, Form } from './common'

type Item = Entry | Relation
type View = 'entries' | 'relations' | 'timeline' | 'graph' | 'map'
type Edit = { kind: 'entry'; item?: Entry } | { kind: 'relation'; item?: Relation }

const stages = { planted: '已埋设', developing: '推进中', resolved: '已回收' }
const entityLinks = new Set(['character_id', 'event_id', 'place_id', 'plot_id', 'item_id', 'owner_id',
  'scene_id', 'character_ids', 'requires_knowledge_ids', 'violates_rule_ids', 'contradicts_event_ids', 'scene_ids'])
function linksTo(data: Record<string, unknown>, id: number) {
  return Object.entries(data).some(([key, value]) => entityLinks.has(key) &&
    (value === id || Array.isArray(value) && value.includes(id)))
}
function Graph({ entries, relations, open }: { entries: Entry[]; relations: Relation[]; open: (item: Entry) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const graph = cytoscape({
      container: ref.current,
      elements: [
        ...entries.map(e => ({ data: { id: String(e.id), name: e.title, status: e.status } })),
        ...relations.map(r => ({ data: {
          id: 'edge' + r.id, source: String(r.source_id), target: String(r.target_id), name: r.label,
        } })),
      ],
      style: [
        { selector: 'node', style: { label: 'data(name)', 'background-color': '#3f715d', 'font-size': 13, 'text-valign': 'bottom', 'text-margin-y': 6 } },
        { selector: 'node[status="draft"]', style: { 'background-color': '#c89a57' } },
        { selector: 'edge', style: {
          label: 'data(name)', 'curve-style': 'bezier', 'target-arrow-shape': 'triangle',
          'line-color': '#a6b6aa', 'target-arrow-color': '#a6b6aa', 'font-size': 12,
          'text-background-color': '#fff', 'text-background-opacity': 1, 'text-background-padding': '4px',
        } },
      ],
      layout: { name: 'cose', animate: false, padding: 56, nodeRepulsion: () => 12000 },
      maxZoom: 2,
    })
    graph.on('tap', 'node', event => {
      const entry = entries.find(e => e.id === Number(event.target.id()))
      if (entry) open(entry)
    })
    return () => { graph.destroy() }
  }, [entries, relations])
  return <div className="graph" ref={ref} />
}

type Shot = {
  number: number; paragraph?: number; offset?: number; excerpt?: string; shot_size?: string
  camera?: string; sound?: string; duration_seconds?: number; subject_position?: 'left' | 'center' | 'right'
}

function FramingGuide({ shot }: { shot: Shot }) {
  const x = shot.subject_position === 'left' ? 65 : shot.subject_position === 'right' ? 255 : 160
  const radius = shot.shot_size?.includes('特写') ? 25 : shot.shot_size?.includes('近') ? 17 :
    shot.shot_size?.includes('中') ? 11 : 7
  return <svg viewBox="0 0 320 180" role="img" aria-label="镜头构图示意" className="framingGuide">
    <rect width="320" height="180" fill="#e3ece5" />
    <path d="M0 120 H320 V180 H0Z" fill="#c4d6c8" />
    <path d="M107 0 V180 M213 0 V180 M0 60 H320 M0 120 H320" stroke="#91a99a" strokeDasharray="4 4" />
    <circle cx={x} cy={75 - radius} r={radius} fill="#668578" />
    <path d={`M ${x-radius} 130 L ${x-radius} 87 Q ${x} 65 ${x+radius} 87 L ${x+radius} 130 Z`} fill="#668578" />
  </svg>
}

function Shots({ data }: { data: Record<string, unknown> }) {
  const [shots, setShots] = useState<Shot[]>(() => Array.isArray(data.shots) ? data.shots : [])
  function edit(index: number, value: Partial<Shot>) {
    setShots(items => items.map((shot, i) => i === index ? { ...shot, ...value } : shot))
  }
  return <>
    <input type="hidden" name="shots" value={JSON.stringify(shots)} />
    {shots.map((shot, index) => <fieldset key={index}>
      <legend>镜头 {index + 1}</legend>
      {shot.paragraph != null && <small>原文版本 {String(data.chapter_version)} · 第 {shot.paragraph} 段</small>}
      <label>景别<input value={shot.shot_size || ''} onChange={e => edit(index, { shot_size: e.target.value })} /></label>
      <label>主体位置<select value={shot.subject_position || 'center'} onChange={e => edit(index, { subject_position: e.target.value as Shot['subject_position'] })}>
        <option value="left">左侧</option><option value="center">中央</option><option value="right">右侧</option>
      </select></label>
      <FramingGuide shot={shot} />
      <label>机位与运镜<input value={shot.camera || ''} onChange={e => edit(index, { camera: e.target.value })} /></label>
      <label>画面<textarea value={shot.excerpt || ''} onChange={e => edit(index, { excerpt: e.target.value })} /></label>
      <label>声音<input value={shot.sound || ''} onChange={e => edit(index, { sound: e.target.value })} /></label>
      <label>时长（秒）<input type="number" min="0" step="any" value={shot.duration_seconds ?? ''}
        onChange={e => edit(index, { duration_seconds: e.target.value ? Number(e.target.value) : undefined })} /></label>
      <button type="button" onClick={() => setShots(items => items.filter((_, i) => i !== index))}>移除镜头</button>
    </fieldset>)}
    <button type="button" onClick={() => setShots(items => [...items, { number: items.length + 1 }])}><Plus />添加镜头</button>
  </>
}

function ScriptScenes({ data, entries }: { data: Record<string, unknown>; entries: Entry[] }) {
  const [ids, setIds] = useState<number[]>(() => Array.isArray(data.scene_ids) ? data.scene_ids.map(Number) : [])
  const scenes = entries.filter(entry => entry.kind === 'scene')
  function move(index: number, direction: number) {
    setIds(current => {
      const next = [...current]
      const target = index + direction
      if (target < 0 || target >= next.length) return current
      const [scene] = next.splice(index, 1)
      next.splice(target, 0, scene)
      return next
    })
  }
  return <fieldset>
    <legend>剧本场次</legend>
    <input type="hidden" name="scene_ids" value={JSON.stringify(ids)} />
    {ids.map((id, index) => <div key={id} className="filters">
      <span>{index + 1}. {scenes.find(scene => scene.id === id)?.title || id}</span>
      <button type="button" disabled={!index} onClick={() => move(index, -1)}>上移</button>
      <button type="button" disabled={index === ids.length - 1} onClick={() => move(index, 1)}>下移</button>
      <button type="button" onClick={() => setIds(current => current.filter(value => value !== id))}>移除</button>
    </div>)}
    <select aria-label="添加场景" value="" onChange={event => {
      const id = Number(event.target.value)
      if (id) setIds(current => [...current, id])
    }}>
      <option value="">选择场景</option>
      {scenes.filter(scene => !ids.includes(scene.id)).map(scene => <option key={scene.id} value={scene.id}>{scene.title}</option>)}
    </select>
  </fieldset>
}

function EntryFields({ item, entries, chapters }: { item?: Entry; entries: Entry[]; chapters: ChapterSummary[] }) {
  const [kind, setKind] = useState<Kind>(item?.kind || 'character')
  const data = item?.data || {}
  function select(key: string, label: string, type?: Kind) {
    const multiple = key.endsWith('_ids')
    const value = data[key]
    return <label>{label}<select name={key} multiple={multiple} defaultValue={
      multiple ? Array.isArray(value) ? value.map(String) : [] : String(value || '')
    }>
      {!multiple && <option value="">未关联</option>}
      {entries.filter(e => (!type || e.kind === type) && e.id !== item?.id).map(e =>
        <option key={e.id} value={e.id}>{e.title}</option>)}
    </select></label>
  }
  return <>
    <label>类别<select name="kind" value={kind} disabled={!!item} onChange={e => setKind(e.target.value as Kind)}>
      {Object.entries(kinds).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
    </select></label>
    <Field name="title" label="名称" required value={item?.title} />
    <Field name="category" label="自定义分类" value={item?.category} />
    {kind === 'event' && <>
      <Field name="world_time" label="开始时间（ISO 8601）" value={String(data.world_time || '')} />
      <Field name="end_time" label="结束时间（ISO 8601）" value={String(data.end_time || '')} />
      <label>叙事顺序<input type="number" name="narrative_order" defaultValue={String(data.narrative_order ?? '')} /></label>
      {select('plot_id', '剧情线', 'plot')}
      <label>最高速度（公里/小时）<input type="number" name="max_speed_kmh" min="0" step="any" defaultValue={String(data.max_speed_kmh ?? '')} /></label>
      {select('item_id', '物品', 'item')}
      {select('owner_id', '物品归属')}
      {select('requires_knowledge_ids', '所需知识（可多选）', 'knowledge')}
      {select('violates_rule_ids', '违反的规则（可多选）', 'rule')}
      {select('contradicts_event_ids', '矛盾事件（可多选）', 'event')}
    </>}
    {['scene', 'event'].includes(kind) && select('character_ids', '参与人物（可多选）', 'character')}
    {['scene', 'event', 'state'].includes(kind) && select('place_id', '所在地点', 'place')}
    {['growth', 'state', 'knowledge'].includes(kind) && <>
      {select('character_id', '人物', 'character')}
      {select('event_id', '事件', 'event')}
    </>}
    {kind === 'state' && <Field name="state_status" label="人物状态" value={String(data.status || '')} />}
    {kind === 'scene' && <>
      <Field name="time" label="场景时间" value={String(data.time || '')} />
      <Field name="action" label="动作" multiline value={String(data.action || '')} />
      <Field name="dialogue" label="对白" multiline value={String(data.dialogue || '')} />
    </>}
    {kind === 'storyboard' && <>
      {select('scene_id', '所属场景', 'scene')}
      <Shots data={data} />
    </>}
    {kind === 'screenplay' && <ScriptScenes data={data} entries={entries} />}
    {kind === 'foreshadow' && <>
      <label>进展<select name="stage" defaultValue={String(data.stage || 'planted')}>
        {Object.entries(stages).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
      </select></label>
      <label>回收章节<select name="resolved_chapter_id" defaultValue={String(data.resolved_chapter_id || '')}>
        <option value="">未关联</option>
        {chapters.map(c => <option key={c.id} value={c.id}>{c.title}</option>)}
      </select></label>
    </>}
    {kind === 'place' && ['latitude', 'longitude'].map(key => <label key={key}>{key === 'latitude' ? '纬度' : '经度'}
      <input name={key} type="number" step="any" min={key === 'latitude' ? -90 : -180}
        max={key === 'latitude' ? 90 : 180} defaultValue={String(data[key] ?? '')} /></label>)}
    <Field name="body" label="内容" multiline value={item?.body} />
    <details><summary>扩展属性</summary>
      <Field name="data" label="JSON 对象" multiline value={JSON.stringify(data, null, 2)} />
    </details>
  </>
}

function WorldForm({ edit, entries, chapters, path, close, refresh }: {
  edit: Edit; entries: Entry[]; chapters: ChapterSummary[]; path: string; close: () => void; refresh: () => Promise<void>
}) {
  const { item } = edit
  const route = path + (edit.kind === 'entry' ? '/entries' : '/relations') + (item ? '/' + item.id : '')
  const [error, setError] = useState('')
  const endpoints = entries.map(e => <option key={e.id} value={e.id}>{kinds[e.kind]} · {e.title}</option>)
  return <Dialog title={(item ? '编辑' : '新建') + (edit.kind === 'entry' ? '条目' : '关系')} close={close}>
    <Form submit={async values => {
      const body: Record<string, unknown> = {
        status: values.get('status'), body: values.get('body'), chapter_id: Number(values.get('chapter_id')) || null,
      }
      if (item) body.version = item.version
      if (edit.kind === 'relation') {
        body.source_id = Number(values.get('source_id'))
        body.target_id = Number(values.get('target_id'))
        body.label = values.get('label')
      } else {
        body.title = values.get('title')
        body.kind = edit.item?.kind || values.get('kind')
        body.category = values.get('category')
        const data = JSON.parse(String(values.get('data')))
        if (!data || Array.isArray(data) || typeof data !== 'object') throw new Error('扩展属性需为 JSON 对象')
        for (const key of ['character_id', 'event_id', 'plot_id', 'place_id', 'latitude', 'longitude', 'narrative_order', 'owner_id', 'item_id', 'max_speed_kmh', 'scene_id', 'resolved_chapter_id']) {
          if (!values.has(key)) continue
          if (values.get(key) === '') delete data[key]
          else data[key] = Number(values.get(key))
        }
        for (const key of ['world_time', 'end_time', 'stage', 'state_status', 'time', 'action', 'dialogue']) {
          if (!values.has(key)) continue
          const field = key === 'state_status' ? 'status' : key
          const value = String(values.get(key)).trim()
          if (value) data[field] = value
          else delete data[field]
        }
        if (body.kind === 'event' || body.kind === 'scene') {
          const keys = ['character_ids']
          if (body.kind === 'event') keys.push('requires_knowledge_ids', 'violates_rule_ids', 'contradicts_event_ids')
          for (const key of keys) data[key] = values.getAll(key).map(Number)
        }
        if (values.has('shots')) {
          data.shots = JSON.parse(String(values.get('shots'))).map((shot: Shot, i: number) => ({ ...shot, number: i + 1 }))
        }
        if (values.has('scene_ids')) data.scene_ids = JSON.parse(String(values.get('scene_ids')))
        body.data = data
      }
      await api(route, item ? 'PUT' : 'POST', body)
      close()
      await refresh()
    }}>
      {edit.kind === 'entry' ? <EntryFields item={edit.item} entries={entries} chapters={chapters} /> : <>
        <label>起点<select name="source_id" required defaultValue={edit.item?.source_id}>{endpoints}</select></label>
        <Field label="关系" name="label" required value={edit.item?.label} />
        <label>终点<select name="target_id" required defaultValue={edit.item?.target_id}>{endpoints}</select></label>
        <Field label="说明" name="body" multiline value={item?.body} />
      </>}
      <label>关联章节<select name="chapter_id" defaultValue={item?.chapter_id ?? ''}>
        <option value="">未关联</option>
        {chapters.map(c => <option key={c.id} value={c.id}>{c.title}</option>)}
      </select></label>
      <label>设定状态<select name="status" defaultValue={item?.status || 'draft'}>
        <option value="draft">临时构思</option><option value="canon">正式设定</option>
      </select></label>
    </Form>
    {item && <button className="danger" onClick={async () => {
      if (!confirm('确认永久删除？')) return
      try { await api(route, 'DELETE'); close(); await refresh() } catch (e) { setError(message(e)) }
    }}><Trash2 />删除</button>}
    {error && <p role="alert">{error}</p>}
  </Dialog>
}

export function World({ path, chapters, readonly, openChapter }: {
  readonly: boolean; path: string; chapters: ChapterSummary[]; openChapter: (id: number) => void
}) {
  const [entries, setEntries] = useState<Entry[]>([])
  const [relations, setRelations] = useState<Relation[]>([])
  const [view, setView] = useState<View>('entries')
  const [edit, setEdit] = useState<Edit>()
  const [detail, setDetail] = useState<Entry>()
  const [kind, setKind] = useState('')
  const [status, setStatus] = useState('')
  const [order, setOrder] = useState('world')
  const [error, setError] = useState('')
  async function refresh() {
    try {
      const [items, edges] = await Promise.all([api<Entry[]>(path + '/entries'), api<Relation[]>(path + '/relations')])
      setEntries(items)
      setRelations(edges)
      setError('')
    } catch (e) { setError(message(e)) }
  }
  useEffect(() => { refresh() }, [path])
  const items = entries.filter(e => !status || status === e.status)
  const visible = items.filter(e => view === 'timeline' ? e.kind === 'event' : view === 'map' ? e.kind === 'place' : !kind || e.kind === kind)
  if (view === 'timeline') visible.sort((a, b) => order === 'world'
    ? String(a.data.world_time || '∞').localeCompare(String(b.data.world_time || '∞'))
    : Number(a.data.narrative_order ?? Infinity) - Number(b.data.narrative_order ?? Infinity))
  const labels = new Map(entries.map(e => [e.id, e.title]))
  const edges = relations.filter(r => !status || r.status === status)
  const graphEdges = edges.filter(r => items.some(e => e.id === r.source_id) && items.some(e => e.id === r.target_id))
  const open = (item: Entry) => !readonly && setEdit({ kind: 'entry', item })
  function row(item: Item) {
    const title = 'title' in item ? item.title : labels.get(item.source_id) + ' → ' + item.label + ' → ' + labels.get(item.target_id)
    return <div key={item.id}><button className="entry" disabled={readonly} onClick={() => 'title' in item ? open(item) : setEdit({ kind: 'relation', item })}>
      <small>{'kind' in item && kinds[item.kind] + ' · '}{item.status === 'canon' ? '正式设定' : '临时构思'}</small>
      {'kind' in item && !!item.data.generated_by_run_id && <small>助手辅助</small>}
      <strong>{title}</strong>
      {'kind' in item && <span>{item.category} {item.kind === 'event' && String(item.data.world_time || '未定时间') + ' · 叙事顺序 ' + String(item.data.narrative_order ?? '未定')}
        {item.kind === 'foreshadow' && stages[item.data.stage as keyof typeof stages]}</span>}
      <span>{item.body}</span>
      {item.chapter_id && <small>{chapters.find(c => c.id === item.chapter_id)?.title}</small>}
    </button>
      {'kind' in item && <button className="secondary" onClick={() => setDetail(item)}>查看关联</button>}
      {'kind' in item && item.kind === 'screenplay' && <span className="filters">
        {(['md', 'docx'] as const).map(format => <a key={format} href={'./api/' + path + '/screenplays/' + item.id + '/export?format=' + format}
          onClick={event => event.stopPropagation()}>导出 {format.toUpperCase()}</a>)}
      </span>}
      {'kind' in item && item.kind === 'storyboard' &&
        <a href={'./api/' + path + '/storyboards/' + item.id + '/sheet'}>下载分镜画板 SVG</a>}
    </div>
  }
  return <section className="section worldView">
    <header className="sectionHead"><div><span className="eyebrow">STORY BIBLE</span><h1>世界与剧情</h1>
      <p className="subtle">整理人物、地点、事件与故事关系。</p></div>
      {!readonly && <button className="primary" onClick={() => setEdit(view === 'relations' || view === 'graph' ? { kind: 'relation' } : { kind: 'entry' })}>
        <Plus />{view === 'relations' || view === 'graph' ? '新建关系' : '新建条目'}
      </button>}
    </header>
    <nav>{Object.entries({ entries: '设定', relations: '关系', graph: '图谱', timeline: '时间线', map: '地图' }).map(([key, title]) =>
      <button key={key} className={view === key ? 'active' : ''} onClick={() => setView(key as View)}>{title}</button>)}</nav>
    <div className="filters">
      {view === 'entries' && <select aria-label="类别" value={kind} onChange={e => setKind(e.target.value)}>
        <option value="">全部类别</option>
        {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>}
      <select aria-label="设定状态" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">全部状态</option><option value="canon">正式设定</option><option value="draft">临时构思</option>
      </select>
      {view === 'timeline' && <select value={order} onChange={e => setOrder(e.target.value)}>
        <option value="world">世界时间</option><option value="narrative">叙事顺序</option>
      </select>}
    </div>
    {error && <p role="alert">{error}</p>}
    {view === 'graph' ? <Graph entries={items} relations={graphEdges} open={open} /> :
      view === 'map' ? <div className="map">{visible.filter(e => e.data.latitude != null && e.data.longitude != null).map(e =>
        <button key={e.id} style={{ left: (Number(e.data.longitude) + 180) / 3.6 + '%', top: (90 - Number(e.data.latitude)) / 1.8 + '%' }}
          onClick={() => open(e)}>{e.title}</button>)}</div> :
      <div className="cards">{(view === 'relations' ? edges : visible).map(row)}</div>}
    {edit && <WorldForm edit={edit} entries={entries} chapters={chapters} path={path} close={() => setEdit(undefined)} refresh={refresh} />}
    {detail && <Dialog title={detail.title} close={() => setDetail(undefined)}>
      <p className="subtle">{kinds[detail.kind]} · {detail.status === 'canon' ? '正式设定' : '临时构思'}</p>
      <p>{detail.body || '暂无说明'}</p>
      <h3>关联条目</h3>
      {entries.filter(entry => entry.id !== detail.id && (
        edges.some(edge => (edge.source_id === detail.id && edge.target_id === entry.id) ||
          (edge.target_id === detail.id && edge.source_id === entry.id)) ||
        linksTo(detail.data, entry.id) || linksTo(entry.data, detail.id)
      )).map(entry => <button className="linkedItem" key={entry.id} onClick={() => setDetail(entry)}>
        {kinds[entry.kind]} · {entry.title}
      </button>)}
      {!readonly && <button className="primary" onClick={() => { setEdit({ kind: 'entry', item: detail }); setDetail(undefined) }}>编辑条目</button>}
      {detail.chapter_id && <button className="secondary" onClick={() => {
        openChapter(detail.chapter_id!); setDetail(undefined)
      }}>打开关联章节</button>}
    </Dialog>}
  </section>
}
