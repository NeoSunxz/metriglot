// Conversations live outside the components, so an answer goes on while you look at another page.
import { useSyncExternalStore } from 'react'
import { api, type Attached, RequestError, stream, type Conversation, type Message, type Part } from '../api'
import { t } from '../i18n'
import { go } from '../router'
import { failed, toast } from '../ui'
import { forgetFavorites } from './favorites'

export interface Thread {
  messages: Message[]
  loading: boolean
  error: RequestError | null
}

const NEW = 'new'
const EMPTY: Thread = { messages: [], loading: false, error: null }
const threads = new Map<string, Thread>()
const running = new Map<string, AbortController>()
const listeners = new Set<() => void>()
let conversations: Conversation[] | null = null

const subscribe = (l: () => void) => (listeners.add(l), () => void listeners.delete(l))
const changed = () => listeners.forEach((l) => l())

export const useThread = (id: string) =>
  useSyncExternalStore(subscribe, () => threads.get(id || NEW) ?? EMPTY)
export const useConversations = () => useSyncExternalStore(subscribe, () => conversations)

function set(id: string, change: Partial<Thread>) {
  threads.set(id, { ...(threads.get(id) ?? EMPTY), ...change })
  changed()
}

let ticking = 0

export async function loadConversations() {
  const data = await api<{ conversations: Conversation[] }>('conversations')
  conversations = data.conversations
  changed()
  // Answers that this page does not follow, such as those of another browser.
  clearTimeout(ticking)
  if (conversations.some((c) => c.running && !running.has(c.id)))
    ticking = window.setTimeout(() => void loadConversations().catch(() => {}), 5000)
}

export async function changeConversation(id: string, change: { title?: string; pinned?: boolean }) {
  await api('conversation/change', { id, ...change })
  await loadConversations()
}

export async function deleteConversation(id: string) {
  running.get(id)?.abort()
  await api('conversation/delete', { id })
  threads.delete(id)
  await loadConversations()
}

export async function open(id: string) {
  if (running.has(id) || (threads.has(id) && !threads.get(id)!.error)) return
  set(id, { loading: true, error: null })
  try {
    await load(id)
  } catch (e) {
    set(id, { loading: false, error: e as RequestError })
  }
}

/** What is stored, and the answer that is still being written, if there is one. */
async function load(id: string) {
  const { messages, running: going } = await api<{ messages: Message[]; running: boolean }>('conversation', { id })
  if (!going && messages.at(-1)?.role === 'user') messages.push(lost(messages.at(-1)!))
  set(id, { messages, loading: false, error: null })
  if (going && !running.has(id)) void follow(id, messages, null)
}

/** The server was started again while it wrote the answer. */
const lost = (question: Message): Message => ({
  id: null, role: 'assistant', content: '', status: 'error', created_at: question.created_at,
  parts: [{ type: 'error', error: { code: 'INTERRUPTED', message: t('interrupted') } }],
})

export function reset() {
  for (const c of running.values()) c.abort()
  threads.clear()
  conversations = null
  forgetFavorites()
  changed()
}

/** The server confirms it at the end of the answer. */
export async function stop(id: string) {
  const messages = threads.get(id)?.messages
  const last = messages?.at(-1)
  if (last?.status !== 'streaming') return
  set(id, { messages: [...messages!.slice(0, -1), { ...last, stopping: true }] })
  await api('chat/stop', { id }).catch(failed)
}

const looking = (id: string) => !document.hidden && window.location.hash === `#/c/${id}`

/** Someone reads this conversation, so it is not new any more. */
export function seen(id: string) {
  const entry = conversations?.find((c) => c.id === id)
  if (!entry?.unread || document.hidden) return
  conversations = conversations!.map((c) => (c.id === id ? { ...c, unread: false } : c))
  changed()
  void api('conversation/change', { id, unread: false }).catch(() => {})
}

export function rate(id: string, message: number, rating: number) {
  const messages = threads.get(id)!.messages.map((m) => (m.id === message ? { ...m, rating } : m))
  set(id, { messages })
}

interface Question {
  text: string
  files?: Attached[]
  login?: string
  model?: string
  replace?: Message // ask again from this question on
}

export async function ask(from: string, question: Question) {
  if (running.has(from || NEW)) return
  const before = threads.get(from || NEW)?.messages ?? []
  const kept = question.replace ? before.slice(0, before.indexOf(question.replace)) : before
  const { text, login, model, replace, files = [] } = question
  const mine: Message = { id: null, role: 'user', content: text, parts: files, status: 'done' }
  const body = { text, login, model, conversation: from || undefined, replace: replace?.id ?? undefined, attachments: files.map((f) => f.id) }
  await follow(from || NEW, [...kept, mine], body)
}

/** Show an answer while it is written: of a new question, or without `body` of one asked before. */
async function follow(from: string, asked: Message[], body: object | null) {
  let id = from
  const control = new AbortController()
  running.set(id, control)
  const mine = asked.at(-1)!
  const empty: Message = { id: null, role: 'assistant', content: '', parts: [], status: 'streaming', started: Date.now() }
  if (!body && mine.created_at) empty.started = new Date(mine.created_at).getTime()
  let answer = empty
  const show = (change: Partial<Message> = {}) => {
    // Other parts of the page may have changed the last message, too.
    const stopping = threads.get(id)?.messages.at(-1)?.stopping
    answer = { ...answer, stopping, ...change }
    set(id, { messages: [...asked, answer], error: null })
  }
  show()

  async function read(path: string, body: object) {
    for await (const event of stream(path, body, control.signal)) {
      if (event.type === 'start') {
        mine.id = event.question_id
        answer = { ...empty, started: answer.started } // it comes from the beginning again
        if (id === NEW) {
          id = event.conversation.id
          running.delete(NEW)
          running.set(id, control)
          threads.delete(NEW)
          show()
          // Follow the conversation to its own address, unless the reader has moved on.
          if (/^#?\/?$/.test(window.location.hash)) go(`c/${id}`, true)
        }
        void loadConversations().catch(() => {})
      } else if (event.type === 'done') {
        const { message_id, usage, ms, cut_off } = event
        show({ status: 'done', id: message_id, usage, ms, cut_off })
      } else if (event.type === 'stopped') show({ status: 'stopped' })
      else if (event.type === 'writing') show({ writing: true })
      else if (event.type === 'thought') {
        const last = answer.parts.at(-1)
        if (last?.type === 'thinking') show({ parts: [...answer.parts.slice(0, -1), { ...last, ms: event.ms }] })
      } else {
        show({ parts: added(answer.parts, event), writing: false })
        if (event.type === 'error')
          show({ status: 'error', id: event.message_id ?? null, ms: event.ms, usage: event.usage })
      }
    }
    if (answer.status === 'streaming') throw new Error('incomplete')
  }

  let missed = false
  try {
    if (body) await read('chat', body)
    else await read('chat/watch', { id })
  } catch (first) {
    let e = first
    // The connection was lost, but the server goes on.
    for (let round = 0; round < 6 && !control.signal.aborted && id !== NEW && !(e instanceof RequestError); round++) {
      await new Promise((r) => setTimeout(r, 1000 * 2 ** round))
      try {
        await read('chat/watch', { id })
        e = null
      } catch (next) {
        e = next
      }
      if (!e) break
    }
    if (e instanceof RequestError && e.code === 'NOT_FOUND') missed = true
    else if (e && !control.signal.aborted) {
      const message = e instanceof RequestError ? e.message : t('interrupted')
      const code = e instanceof RequestError ? e.code : 'INTERRUPTED'
      show({ status: 'error', parts: added(answer.parts, { type: 'error', error: { code, message } }) })
    }
  } finally {
    running.delete(id)
    changed()
  }
  if (control.signal.aborted) return
  // What was stored has the ids needed to ask again or to give feedback.
  if (id !== NEW && (missed || answer.status === 'stopped')) await load(id).catch(() => {})
  if (id !== NEW && !looking(id)) {
    await api('conversation/change', { id, unread: true }).catch(() => {})
    const title = conversations?.find((c) => c.id === id)?.title ?? ''
    toast(t('answer_ready', { title }), { label: t('open'), run: () => go(`c/${id}`) })
  }
  await loadConversations().catch(() => {})
}

function added(parts: Part[], event: Part): Part[] {
  const last = parts.at(-1)
  if ((event.type === 'text' || event.type === 'thinking') && last?.type === event.type)
    return [...parts.slice(0, -1), { ...last, text: last.text + event.text }]
  return [...parts, event]
}
