import type { JSONContent } from '@tiptap/react'

// Storage may be unavailable in private browsing or when the device is full.
export function readSetting(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}

export function writeSetting(key: string, value: string | null): boolean {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
    return true
  } catch { return false }
}

export const workspaceKey = (user: number) => 'narrative:workspace:' + user
export const chapterKey = (user: number, work: number) => 'narrative:chapter:' + user + ':' + work
export const draftPrefix = (user: number, work: number, chapter: number) =>
  `narrative:draft:${user}:${work}:${chapter}:`

export type LocalDraft = { key: string; version: number; content: JSONContent; updated: number }

export function draftText(node: JSONContent): string {
  if (node.type === 'text') return node.text || ''
  if (node.type === 'hardBreak') return '\n'
  return (node.content || []).map(draftText).join(['paragraph', 'heading'].includes(node.type || '') ? '' : '\n')
}

export function findDraft(prefix: string): LocalDraft | undefined {
  try {
    const drafts: LocalDraft[] = []
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i)
      if (!key?.startsWith(prefix)) continue
      try {
        const value = JSON.parse(localStorage.getItem(key) || 'null')
        if (Number.isInteger(value?.version) && value.version > 0 && Number.isFinite(value.updated) &&
          value.content?.type === 'doc' && Array.isArray(value.content.content)) {
          drafts.push({ key, ...value })
        }
      } catch { /* Ignore invalid local records. */ }
    }
    return drafts.sort((a, b) => b.updated - a.updated)[0]
  } catch { return undefined }
}
