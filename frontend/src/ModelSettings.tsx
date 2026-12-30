import { useEffect, useState } from 'react'
import { api, ApiError, message } from './api'
import { Dialog } from './common'

type StoredService = { url: string; model: string; has_key: boolean }
type Stored = {
  version: number; writable: boolean; source: 'database' | 'environment'
  chat: StoredService & { max_tokens: number; stream_usage: boolean }
  embedding: StoredService & { revision: string }
}
type Service = StoredService & { enabled: boolean; key: string; clear_key: boolean }
type Chat = Service & { max_tokens: number; stream_usage: boolean }
type Embedding = Service & { revision: string }
type Kind = 'chat' | 'embedding'

function service(value: StoredService): Service {
  return { ...value, enabled: !!value.url, key: '', clear_key: false }
}
function payload(value: Service) {
  return {
    url: value.enabled ? value.url.trim() : '', model: value.enabled ? value.model.trim() : '',
    key: value.enabled ? value.key : '', clear_key: !value.enabled || value.clear_key,
  }
}

export function ModelSettings({ close, saved }: { close: () => void; saved: () => void }) {
  const [original, setOriginal] = useState<Stored>()
  const [chat, setChat] = useState<Chat>()
  const [embedding, setEmbedding] = useState<Embedding>()
  const [kind, setKind] = useState<Kind>('chat')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function load() {
    setError('')
    try {
      const data = await api<Stored>('admin/model-settings')
      setOriginal(data)
      setChat({ ...service(data.chat), max_tokens: data.chat.max_tokens, stream_usage: data.chat.stream_usage })
      setEmbedding({ ...service(data.embedding), revision: data.embedding.revision })
    } catch (e) { setError(message(e)) }
  }
  useEffect(() => { void load() }, [])

  function body() {
    if (!original || !chat || !embedding) throw new Error('配置尚未加载')
    return {
      version: original.version,
      chat: { ...payload(chat), max_tokens: Number(chat.max_tokens), stream_usage: chat.stream_usage },
      embedding: { ...payload(embedding), revision: embedding.enabled ? embedding.revision.trim() : '' },
    }
  }
  async function test(target: Kind) {
    if (!original || !window.confirm('连接测试会向所填服务发送固定测试文本，可能产生少量费用。继续？')) return
    setBusy(true); setError(''); setNotice('')
    try {
      const settings = body()
      // Test only the selected service. Keep the other service at its saved values.
      if (target === 'chat') {
        settings.embedding = { url: original.embedding.url, model: original.embedding.model,
          key: '', clear_key: false, revision: original.embedding.revision }
      } else {
        settings.chat = { url: original.chat.url, model: original.chat.model, key: '', clear_key: false,
          max_tokens: original.chat.max_tokens, stream_usage: original.chat.stream_usage }
      }
      await api('admin/model-settings/test', 'POST', { kind: target, settings, confirm_external: true })
      setNotice('连接测试通过。保存后配置才会生效。')
    } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }
  async function save() {
    setBusy(true); setError(''); setNotice('')
    try {
      await api('admin/model-settings', 'PUT', body())
      saved()
      close()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : message(e))
    } finally { setBusy(false) }
  }
  const selected = kind === 'chat' ? chat : embedding
  function change(patch: Partial<Service>) {
    if (kind === 'chat') setChat(value => value && { ...value, ...patch })
    else setEmbedding(value => value && { ...value, ...patch })
    setNotice(''); setError('')
  }
  return <Dialog title="模型配置向导" close={() => { if (!busy) close() }} className="modelSettingsDialog">
    <p className="subtle">配置对整个工作室生效。密钥仅保存在服务端，已保存的密钥不会显示。</p>
    <nav className="settingsTabs" aria-label="服务类型">
      <button className={kind === 'chat' ? 'active' : ''} onClick={() => { setKind('chat'); setError(''); setNotice('') }}>聊天模型</button>
      <button className={kind === 'embedding' ? 'active' : ''} onClick={() => { setKind('embedding'); setError(''); setNotice('') }}>向量检索</button>
    </nav>
    {!original && !error && <p>正在加载配置…</p>}
    {original && !original.writable && <p role="alert">部署缺少 STUDIO_SETTINGS_KEY。请先按部署文档完成初始化。</p>}
    {selected && chat && embedding && <form onSubmit={event => { event.preventDefault(); void save() }}>
      <ol className="settingsGuide"><li>填写服务信息</li><li>测试连接</li><li>保存配置</li></ol>
      <label className="check"><input type="checkbox" checked={selected.enabled}
        onChange={event => change({ enabled: event.target.checked })} />启用{kind === 'chat' ? '聊天模型' : '向量检索'}</label>
      {selected.enabled && <>
        <label>服务根地址<input type="text" value={selected.url} required placeholder="https://api.example.com/v1"
          onChange={event => change({ url: event.target.value })} /></label>
        <small>使用兼容接口的根地址。容器内的 127.0.0.1 指容器自身。</small>
        <label>模型名称<input value={selected.model} required placeholder="服务商提供的模型 ID"
          onChange={event => change({ model: event.target.value })} /></label>
        <label>API 密钥<input type="password" autoComplete="new-password" value={selected.key}
          placeholder={selected.has_key ? '已保存，留空可保留' : '无密钥的本地服务可留空'}
          onChange={event => change({ key: event.target.value, clear_key: false })} /></label>
        {selected.has_key && <label className="check"><input type="checkbox" checked={selected.clear_key}
          onChange={event => change({ clear_key: event.target.checked, key: '' })} />删除已保存的密钥</label>}
        {selected.has_key && <small>更换服务地址时，请重新填写密钥或明确删除原密钥。</small>}
        {kind === 'chat' ? <>
          <label>单次输出 Token 上限<input type="number" min={128} max={16384} required value={chat.max_tokens}
            onChange={event => setChat({ ...chat, max_tokens: Number(event.target.value) })} /></label>
          <label className="check"><input type="checkbox" checked={chat.stream_usage}
            onChange={event => setChat({ ...chat, stream_usage: event.target.checked })} />请求流式用量信息</label>
          <small>服务商不支持流式用量参数时可以关闭。</small>
        </> : <label>模型版本标识<input required value={embedding.revision} placeholder="固定版本或权重校验标识"
          onChange={event => setEmbedding({ ...embedding, revision: event.target.value })} /></label>}
      </>}
      {!selected.enabled && selected.has_key && <small>保存关闭状态会删除该服务已保存的密钥。</small>}
      <div className="settingsActions">
        <button type="button" className="secondary" disabled={busy || !selected.enabled || !original?.writable}
          onClick={() => void test(kind)}>测试连接</button>
        <button className="primary" disabled={busy || !original?.writable}>保存配置</button>
      </div>
    </form>}
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <button type="button" disabled={busy} onClick={() => void load()}>重新加载已保存配置</button>
  </Dialog>
}
