import { language } from './i18n'

export type Value = string | number | boolean | null
export type Row = Record<string, Value>

export interface Column {
  name: string
  label?: string
  type: string
  /** What stored values are called, for fields that have such a list. */
  values?: Record<string, string>
  grain?: 'day' | 'week' | 'month' | 'quarter' | 'year'
  format?: string // only measures have one
  currency?: string
  currency_field?: string
  better?: 'higher' | 'lower'
}

export interface QueryRequest {
  measures: string[]
  dimensions?: string[]
  filters?: { field: string; op?: string; values: Value[] }[]
  time?: { start?: string; end?: string; grain?: Column['grain'] }
  order_by?: { field: string; desc?: boolean }[]
  limit?: number
}

export interface ApiError {
  code: string
  message: string
}

export interface Result {
  request: QueryRequest
  columns: Column[]
  rows: Row[]
  truncated: boolean
  sql: string
  /** Results that were calculated from an attached table have a name of their own. */
  title?: string
  file?: string
  /** The rows of the earlier period, if the query asked for a comparison. */
  compare?: 'previous' | 'year'
  before?: Row[]
  error?: undefined
}

export type View = 'number' | 'table' | 'pivot' | 'bar' | 'line' | 'area' | 'pie'

/** What people attach to a question. A table keeps its first rows here. */
export type Attached =
  | { type: 'image'; id: string; name: string }
  | { type: 'table'; id: string; name: string; columns: Column[]; rows: Row[]; count: number; truncated: boolean }

export type Part =
  | Attached
  | { type: 'text'; text: string }
  | { type: 'thinking'; text: string; ms?: number }
  | { type: 'lookup'; text: string; ms?: number }
  /** `name` is how the answer refers to the result, such as r2. */
  | ({ type: 'query'; name?: string; ms?: number } & (Result | { error: ApiError }))
  | { type: 'report'; id: string; title: string; ms?: number }
  | { type: 'error'; error: ApiError }

export interface Usage {
  input: number
  cached: number
  output: number
}

export interface Message {
  id: number | null
  role: 'user' | 'assistant'
  content: string
  parts: Part[]
  status: 'done' | 'error' | 'stopped' | 'streaming'
  usage?: Usage | null
  ms?: number | null
  rating?: number
  created_at?: string
  started?: number
  cut_off?: boolean
  /** A report is being written, which takes longer than an answer. */
  writing?: boolean
  /** People asked to stop it, and the server has not confirmed that yet. */
  stopping?: boolean
}

export interface Conversation {
  id: string
  title: string
  pinned: boolean
  /** An answer is being written, or was finished while nobody looked. */
  running: boolean
  unread: boolean
  updated_at: string
}

export interface Measure {
  id: string
  label: string
  description?: string
  format: string
  fields: string[]
  supports_time: boolean
  formula?: string
  currency?: string
  currency_field?: string
}

export interface Field {
  id: string
  label: string
  description?: string
  type: string
  values?: Record<string, string>
  table: string
}

export interface AiModel {
  id: string
  recommended: boolean
  // Only from services that publish a list. Prices are US dollars for a million tokens.
  name?: string
  company?: string
  images?: boolean // whether it can read pictures
  input?: number
  output?: number
}

export interface Me {
  user: { role: 'admin' | 'member' | 'guest'; name: string; username: string | null } | null
  demo: boolean
  can_sign_in: boolean
  own_password: boolean
  can_attach: boolean
  can_link: boolean
  ai: { model: string; models: AiModel[] } | null
  logins: string[]
  open_to_agents: boolean
  starters: string[]
  label: string
  /** `lookups` are the tables that others point to, such as stores and products. */
  model: { label: string; timezone: string; measures: Measure[]; fields: Field[]; lookups: string[] }
}

export class RequestError extends Error {
  constructor(
    message: string,
    readonly code: string,
  ) {
    super(message)
  }
}

async function send(path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const headers: Record<string, string> = { 'Accept-Language': language() }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    const error: ApiError = data?.error ?? { code: 'HTTP', message: response.statusText }
    if (error.code === 'SIGN_IN_REQUIRED') window.dispatchEvent(new Event('signed-out'))
    throw new RequestError(error.message, error.code)
  }
  return response
}

export const apiFile = async (path: string, body: unknown): Promise<Blob> => (await send(path, body)).blob()

export async function api<T>(path: string, body?: unknown): Promise<T> {
  return (await send(path, body)).json()
}

/** One JSON object per line, as they arrive. */
export async function* stream(path: string, body: unknown, signal: AbortSignal) {
  const response = await send(path, body, signal)
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let rest = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    const lines = (rest + value).split('\n')
    rest = lines.pop()!
    for (const line of lines) if (line) yield JSON.parse(line)
  }
}
