// Conversations live outside the components, so an answer goes on while you look at another page.
import { useSyncExternalStore } from 'react'
import { api, RequestError, stream, type Conversation, type Message, type Part } from '../api'
import { t } from '../i18n'
import { go } from '../router'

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

export async function loadConversations() {
  const data = await api<{ conversations: Conversation[] }>('conversations')
  conversations = data.conversations
  changed()
}

export async function changeConversation(id: string, change: { title?: string; pinned?: boolean }) {
  await api('conversation/change', { id, ...change })
  await loadConversations()
}

export async function deleteConversation(id: string) {
  stop(id)
  await api('conversation/delete', { id })
  threads.delete(id)
  await loadConversations()
}

export async function open(id: string) {
  if (threads.has(id) && !threads.get(id)!.error) return
  set(id, { loading: true, error: null })
  try {
    const data = await api<{ messages: Message[] }>('conversation', { id })
    set(id, { messages: data.messages, loading: false })
  } catch (e) {
    set(id, { loading: false, error: e as RequestError })
  }
}

export function reset() {
  for (const c of running.values()) c.abort()
  threads.clear()
  conversations = null
  changed()
}

export const stop = (id: string) => running.get(id || NEW)?.abort()

export function rate(id: string, message: number, rating: number) {
  const messages = threads.get(id)!.messages.map((m) => (m.id === message ? { ...m, rating } : m))
  set(id, { messages })
}

interface Question {
  text: string
  login?: string
  model?: string
  replace?: Message // ask again from this question on
}

export async function ask(from: string, question: Question) {
  let id = from || NEW
  if (running.has(id)) return
  const control = new AbortController()
  running.set(id, control)
  const before = threads.get(id)?.messages ?? []
  const kept = question.replace ? before.slice(0, before.indexOf(question.replace)) : before
  const mine: Message = { id: null, role: 'user', content: question.text, parts: [], status: 'done' }
  let answer: Message = {
    id: null, role: 'assistant', content: '', parts: [], status: 'streaming', started: Date.now(),
  }
  const show = (change: Partial<Message> = {}) => {
    answer = { ...answer, ...change }
    set(id, { messages: [...kept, mine, answer], error: null })
  }
  show()
  try {
    const { text, login, model, replace } = question
    const body = { text, login, model, conversation: from || undefined, replace: replace?.id ?? undefined }
    for await (const event of stream('chat', body, control.signal)) {
      if (event.type === 'start') {
        mine.id = event.question_id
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
      } else if (event.type === 'writing') show({ writing: true })
      else {
        show({ parts: added(answer.parts, event), writing: false })
        if (event.type === 'error')
          show({ status: 'error', id: event.message_id ?? null, ms: event.ms, usage: event.usage })
      }
    }
    if (answer.status === 'streaming') throw new Error('incomplete')
  } catch (e) {
    if (control.signal.aborted) show({ status: 'stopped' })
    else {
      const message = e instanceof RequestError ? e.message : t('interrupted')
      const code = e instanceof RequestError ? e.code : 'INTERRUPTED'
      const parts = added(answer.parts, { type: 'error', error: { code, message } })
      show({ status: 'error', parts })
    }
  } finally {
    running.delete(id)
    changed()
    // What was stored has the ids needed to ask again or to give feedback.
    if (answer.id === null && id !== NEW) {
      setTimeout(async () => {
        const data = await api<{ messages: Message[] }>('conversation', { id }).catch(() => null)
        if (data?.messages.length && !running.has(id)) set(id, { messages: data.messages })
      }, 1500)
    }
  }
}

function added(parts: Part[], event: Part): Part[] {
  const last = parts.at(-1)
  if (event.type === 'text' && last?.type === 'text')
    return [...parts.slice(0, -1), { type: 'text', text: last.text + event.text }]
  return [...parts, event]
}
