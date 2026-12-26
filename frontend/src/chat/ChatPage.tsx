import { FileText } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Message, Result } from '../api'
import { t } from '../i18n'
import { followUps, starters } from '../result/followups'
import { Button, useMe } from '../ui'
import { Composer, type Options } from './Composer'
import { Answer, Question } from './MessageView'
import { ask, open, stop, useThread } from './threads'

export function ChatPage({ id, prefill }: { id: string; prefill?: string }) {
  const me = useMe()
  const thread = useThread(id)
  const [text, setText] = useState(prefill ?? '')
  const [options, setOptions] = useState<Options>({ model: me.ai?.model ?? '', login: me.logins[0] ?? '' })
  const { messages } = thread
  const last = messages.at(-1)
  const running = last?.status === 'streaming'

  useEffect(() => {
    if (id) void open(id)
  }, [id])

  function send(question: string, replace?: Message) {
    setText('')
    const login = me.logins.length > 1 ? options.login : undefined
    void ask(id, { text: question, login, model: options.model || undefined, replace })
  }

  const composer = me.ai ? (
    <div className="flex flex-col gap-2">
      <Composer text={text} setText={setText} running={running} options={options} setOptions={setOptions} onSend={() => send(text.trim())} onStop={() => stop(id)} />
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

  return (
    <div className="flex h-full flex-col">
      <Messages key={id} messages={messages} thread={id} send={send} canAsk={!!me.ai && !running} />
      <div className="no-print mx-auto w-full max-w-4xl px-4 pb-3 sm:px-8">{composer}</div>
    </div>
  )
}

function Start({ composer, onAsk }: { composer: React.ReactNode; onAsk: (q: string) => void }) {
  const me = useMe()
  const questions = me.starters.length ? me.starters : starters(me.model)
  const name = me.user!.name
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex min-h-full max-w-3xl flex-col justify-center gap-7 px-4 py-10 sm:px-8">
        <div className="flex flex-col gap-2 text-center">
          <h1 className="text-3xl font-semibold tracking-tight text-balance">
            {name ? t('home_title_name', { name }) : t('home_title')}
          </h1>
          <p className="text-muted text-balance">{t('home_lead', { label: me.label })}</p>
        </div>
        {composer}
        {me.ai && (
          <div className="grid gap-2 sm:grid-cols-2">
            {questions.map((q) => (
              <button key={q} type="button" onClick={() => onAsk(q)} className="rounded-xl border bg-panel px-4 py-3 text-left text-sm transition-colors hover:border-accent hover:bg-soft">
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function Messages({ messages, thread, send, canAsk }: {
  messages: Message[]; thread: string; send: (q: string, replace?: Message) => void; canAsk: boolean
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
      <div aria-live="polite" aria-busy={last?.status === 'streaming'} className="mx-auto flex max-w-4xl flex-col gap-7 px-4 py-6 sm:px-8">
        {messages.map((m, i) => {
          const asked = messages[i - 1]
          return m.role === 'user' ? (
            <Question key={m.id ?? `q${i}`} message={m} onEdit={canAsk ? (q) => send(q, m) : undefined} />
          ) : (
            <Answer key={`a${asked?.id ?? i}`} message={m} thread={thread} onAgain={canAsk && m === last && asked ? () => send(asked.content, asked) : undefined} />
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
