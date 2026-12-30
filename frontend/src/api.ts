import type { JSONContent } from '@tiptap/react'

export interface User { id: number; username: string; is_admin?: boolean }
export interface Work { is_owner: boolean; id: number; title: string; outline: string; version: number }
export interface Volume extends Work { position: number }
export interface ChapterSummary {
  id: number; title: string; volume_id: number | null; position: number
  word_count: number; version: number; updated_at: string
}
export interface Chapter extends ChapterSummary { content: JSONContent; outline: string }
export interface Version { version: number; title: string; word_count: number; created_at: string; generated_by_run_id?: number | null; save_kind?: 'auto' | 'manual' }
export interface Comment {
  id: number; text: string; quote?: string; version: number; resolved: boolean; created_at: string
}
export const kinds = {
  character: '人物', state: '人物状态', place: '地点', nation: '国家', organization: '组织',
  item: '物品', ability: '能力', rule: '世界规则', custom: '自定义', event: '事件', plot: '剧情线',
  foreshadow: '伏笔', growth: '成长', knowledge: '知识边界', scene: '场景', storyboard: '分镜', screenplay: '影视剧本',
}
export type Kind = keyof typeof kinds
export interface Entry extends Work {
  kind: Kind; body: string; category: string; status: 'draft' | 'canon'
  data: Record<string, unknown>; chapter_id: number | null
}
export interface Relation {
  id: number; source_id: number; target_id: number; label: string; body: string
  status: 'draft' | 'canon'; chapter_id: number | null; version: number
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export function url(path: string) {
  return './api/' + path
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'X-Studio': '1' }
  if (body !== undefined && !(body instanceof FormData)) headers['Content-Type'] = 'application/json'
  const response = await fetch(url(path), {
    method, headers, cache: 'no-store',
    body: body instanceof FormData ? body : JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail
    throw new ApiError(response.status, typeof detail === 'string' ? detail : '请求失败（' + response.status + '）')
  }
  if (response.status === 204) return undefined as T
  return response.json()
}

export function message(error: unknown) {
  if (error instanceof ApiError) return error.message
  if (error instanceof SyntaxError) return '扩展属性格式错误，请输入有效的 JSON 对象'
  return '连接失败，请检查网络后重试'
}

export function date(value: string) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}
