import { useEffect, useRef, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { message } from './api'

export function Dialog({ title, close, children, className }: {
  title: string; close: () => void; children: ReactNode; className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} aria-label={title} className={className} onCancel={event => { event.preventDefault(); close() }}>
    <header><h2>{title}</h2><button type="button" aria-label="关闭" onClick={close}><X /></button></header>
    {children}
  </dialog>
}

export function Form({ submit, children, action = '保存' }: {
  submit: (values: FormData) => Promise<void>; children: ReactNode; action?: string
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <form onSubmit={async event => {
    event.preventDefault()
    if (busy) return
    const values = new FormData(event.currentTarget)
    setError('')
    setBusy(true)
    try { await submit(values) } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }}>
    {children}
    {error && <p role="alert">{error}</p>}
    <button className="primary" disabled={busy}>{busy ? '提交中…' : action}</button>
  </form>
}

export function Field({ name, label, value, required = false, multiline = false, placeholder }: {
  name: string; label: string; value?: string; required?: boolean; multiline?: boolean; placeholder?: string
}) {
  const props = { name, defaultValue: value, required, placeholder }
  return <label>{label}{multiline ? <textarea {...props} rows={5} /> : <input {...props} />}</label>
}
