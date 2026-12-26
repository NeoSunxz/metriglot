import { ArrowUpRight, FileText } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Attached, Message, Result } from '../api'
import { t } from '../i18n'
import { ReportPanel } from '../reports/ReportPanel'
import { followUps, starters } from '../result/followups'
import { Button, useMe } from '../ui'
import { useAttachments } from './attach'
import { Composer, type Options } from './Composer'
import { Answer, Question } from './MessageView'
import { ask, open, seen, stop, useConversations, useThread } from './threads'

let chosen: Options | null = null // stays when a new conversation gets its own address

export function ChatPage({ id, prefill }: { id: string; prefill?: string }) {
  const me = useMe()
  const thread = useThread(id)
  const unread = useConversations()?.find((c) => c.id === id)?.unread
  const [text, setText] = useState(prefill ?? '')
  const [options, setOptions] = useState<Options>(chosen ?? { model: me.ai?.model ?? '', login: me.logins[0] ?? '' })
  const [panel, setPanel] = useState<{ thread: string; report: string } | null>(null)
  const attachments = useAttachments()
  const { messages } = thread
  const last = messages.at(-1)
  const running = last?.status === 'streaming'

  useEffect(() => {
    if (id) void open(id)
  }, [id])
  useEffect(() => {
    if (!unread) return
    seen(id)
    const look = () => seen(id)
    document.addEventListener('visibilitychange', look)
    return () => document.removeEventListener('visibilitychange', look)
  }, [id, unread])

  // Show a report as soon as it is written, if there is room for it.
  const written = running ? last.parts.filter((p) => p.type === 'report') : []
  const fresh = written.at(-1)?.id
  useEffect(() => {
    if (fresh && window.matchMedia('(min-width: 80rem)').matches) setPanel({ thread: id, report: fresh })
  }, [id, fresh])
  const show = useCallback((report: string) => setPanel({ thread: id, report }), [id])

  function send(question: string, replace?: Message) {
    setText('')
    const files = replace ? (replace.parts as Attached[]) : attachments.files
    if (!replace) attachments.clear()
    const login = me.logins.length > 1 ? options.login : undefined
    void ask(id, { text: question, files, login, model: options.model || undefined, replace })
  }

  const composer = me.ai ? (
    <div className="flex flex-col gap-2">
      <Composer
        text={text}
        setText={setText}
        running={running}
        stopping={last?.stopping}
        attachments={attachments}
        options={options}
        setOptions={(o) => setOptions((chosen = o))}
        onSend={() => send(text.trim())}
        onStop={() => void stop(id)}
      />
      <p className="text-center text-xs text-muted">{t('sent_to', { model: options.model })}</p>
    </div>
  ) : (
    <div className="flex flex-col gap-1 rounded-2xl border bg-panel p-5 text-sm">
      <strong>{t('ai_off')}</strong>
      <span className="text-muted">{t(me.user!.role === 'admin' ? 'ai_off_lead' : 'ai_off_user')}</span>
    </div>
  )

  if (thread.loading) return <p className="working p-10 text-center text-sm text-muted">{t('loading')}</p>
  if (thread.error)
    return (
      <div className="flex flex-col items-center gap-3 p-10 text-sm">
        <p>{thread.error.message}</p>
        <Button onClick={() => open(id)}>{t('try_again')}</Button>
      </div>
    )
  if (!messages.length) return <Start composer={composer} onAsk={send} />

  const stamp = messages.flatMap((m) => m.parts).filter((p) => p.type === 'report' && p.id === panel?.report).length
  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <Messages key={id} messages={messages} thread={id} send={send} canAsk={!!me.ai && !running} onReport={show} />
        <div className="no-print mx-auto w-full max-w-3xl px-4 pb-3 sm:px-6">{composer}</div>
      </div>
      {panel?.thread === id && <ReportPanel key={panel.report} id={panel.report} stamp={stamp} onClose={() => setPanel(null)} />}
    </div>
  )
}

function Start({ composer, onAsk }: { composer: React.ReactNode; onAsk: (q: string) => void }) {
  const me = useMe()
  const questions = me.starters.length ? me.starters : starters(me.model)
  const name = me.user!.name
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex min-h-full max-w-3xl flex-col justify-center gap-7 px-4 pt-10 pb-20 sm:px-6">
        <div className="flex flex-col items-center gap-4 text-center">
          <img src="/icon.svg" alt="" className="size-12" />
          <h1 className="text-[28px] leading-tight font-semibold tracking-tight text-balance">
            {name ? t('home_title_name', { name }) : t('home_title')}
          </h1>
          <p className="text-sm text-muted text-balance">{t('home_lead', { label: me.label })}</p>
        </div>
        {composer}
        {me.ai && (
          <div className="flex flex-col px-3">
            {questions.map((q) => (
              <button key={q} type="button" onClick={() => onAsk(q)} className="group flex min-h-12 items-center justify-between gap-4 border-b py-2.5 text-left text-[15px] last:border-0 hover:text-accent">
                {q}
                <ArrowUpRight size={16} className="shrink-0 text-muted group-hover:text-accent" />
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function Messages({ messages, thread, send, canAsk, onReport }: {
  messages: Message[]; thread: string; send: (q: string, replace?: Message) => void; canAsk: boolean
  onReport: (id: string) => void
}) {
  const { model } = useMe()
  const box = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  // Follow the answer while it is written, unless the reader scrolled up.
  useLayoutEffect(() => {
    if (follow.current) box.current!.scrollTop = box.current!.scrollHeight
  }, [messages])
  useEffect(() => {
    const content = box.current!.firstElementChild!
    const observer = new ResizeObserver(() => {
      if (follow.current) box.current!.scrollTop = box.current!.scrollHeight
    })
    observer.observe(content)
    return () => observer.disconnect()
  }, [])

  const last = messages.at(-1)
  const next = useMemo(() => {
    if (last?.role !== 'assistant' || last.status !== 'done') return []
    const result = last.parts.findLast((p) => p.type === 'query' && !p.error && p.rows.length > 0)
    return result ? followUps(result as unknown as Result, model) : []
  }, [last, model])

  // Something to report on, and no report yet.
  const reportable = messages.some((m) => m.parts.some((p) => p.type === 'query' && !p.error)) && !last?.parts.some((p) => p.type === 'report')

  return (
    <div
      ref={box}
      onScroll={(e) => {
        const el = e.currentTarget
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
      }}
      className="print-page min-h-0 flex-1 overflow-y-auto"
    >
      <div aria-live="polite" aria-busy={last?.status === 'streaming'} className="mx-auto flex max-w-3xl flex-col gap-7 px-4 py-6 sm:px-6">
        {messages.map((m, i) => {
          const asked = messages[i - 1]
          return m.role === 'user' ? (
            <Question key={m.id ?? `q${i}`} message={m} onEdit={canAsk ? (q) => send(q, m) : undefined} />
          ) : (
            <Answer key={`a${asked?.id ?? i}`} message={m} thread={thread} onReport={onReport} onAgain={canAsk && m === last && asked ? () => send(asked.content, asked) : undefined} />
          )
        })}
        {canAsk && (next.length > 0 || reportable) && (
          <div className="no-print flex flex-wrap gap-2">
            {next.map((q) => (
              <button key={q} type="button" onClick={() => send(q)} className="rounded-full border bg-panel px-4 py-2 text-left text-sm transition-colors hover:border-accent hover:bg-soft">
                {q}
              </button>
            ))}
            {reportable && (
              <button type="button" onClick={() => send(t('ask_report'))} className="flex items-center gap-1.5 rounded-full border border-accent bg-panel px-4 py-2 text-left text-sm text-accent transition-colors hover:bg-soft">
                <FileText size={15} />{t('make_report')}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
