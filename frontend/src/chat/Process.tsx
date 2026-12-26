import { AlertTriangle, ChevronDown, Database, FileText, Lightbulb, Search } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import type { Message, Part } from '../api'
import { t, type Key } from '../i18n'
import { DataTable } from '../result/DataTable'
import { nameOf, scopeOf } from '../result/format'
import { cx, useMe } from '../ui'

/** How the answer was found: looked-up measures, queries and notes on the way. */
export function Process({ message, steps }: { message: Message; steps: Part[] }) {
  const running = message.status === 'streaming'
  const [open, setOpen] = useState(false)
  const queries = steps.filter((p) => p.type === 'query').length
  const s = Math.max(1, Math.round((message.ms ?? 0) / 1000))
  const list = (
    <ol className="flex flex-col gap-2 text-[13px] leading-5 text-muted">
      {steps.map((p, i) => (
        <li key={i} className="min-w-0"><Step part={p} now={running && p.type === 'thinking' && p.ms === undefined && i === steps.length - 1} /></li>
      ))}
    </ol>
  )
  if (running)
    return (
      <div className="flex flex-col gap-2">
        {steps.length > 0 && list}
        <Clock started={message.started!} name={message.stopping ? 'stopping' : message.writing ? 'writing_seconds' : null} />
      </div>
    )
  if (!steps.length || message.ms === undefined || message.ms === null) return steps.length ? list : null
  const key = queries === 0 ? 'steps_none' : queries === 1 ? 'steps_one' : 'steps_done'
  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex min-h-8 items-center gap-1 self-start text-[13px] text-muted hover:text-ink"
      >
        {t(key, { n: queries, s })}
        <ChevronDown size={15} className={cx('transition-transform', !open && '-rotate-90')} />
      </button>
      {open && list}
    </div>
  )
}

/** One line: what was done, with what, and how long it took. Some open to show more. */
function Line({ icon, name, detail, ms, bad, now, children }: {
  icon: ReactNode; name: string; detail?: ReactNode; ms?: number; bad?: boolean; now?: boolean; children?: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const line = (
    <>
      <span className={cx('flex h-5 shrink-0 items-center', bad ? 'text-warn' : 'text-accent', now && 'working')}>{icon}</span>
      <span className={cx('shrink-0', bad ? 'text-warn' : 'text-ink')}>{name}</span>
      <span className="min-w-0 flex-1 wrap-anywhere">{detail}</span>
      {ms !== undefined && <span className="shrink-0 tabular-nums">{t('seconds', { n: ms < 9950 ? (ms / 1000).toFixed(1) : Math.round(ms / 1000) })}</span>}
    </>
  )
  if (!children) return <div className="flex items-start gap-2.5">{line}</div>
  return (
    <div className="flex flex-col gap-2">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-start gap-2.5 text-left hover:text-ink">
        {line}
        <ChevronDown size={14} className={cx('mt-[3px] shrink-0 transition-transform', !open && '-rotate-90')} />
      </button>
      {open && children}
    </div>
  )
}

function Step({ part, now }: { part: Part; now: boolean }) {
  const { model } = useMe()
  if (part.type === 'text') return <p className="whitespace-pre-wrap text-ink">{part.text.trim()}</p>
  if (part.type === 'error' || part.type === 'image' || part.type === 'table') return null
  if (part.type === 'thinking') {
    const text = part.text.trim()
    return (
      <Line icon={<Lightbulb size={14} />} name={t('step_think')} ms={part.ms} now={now} detail={<span className="line-clamp-1">{now ? text.slice(-120) : text}</span>}>
        <p className="max-h-72 overflow-y-auto rounded-xl bg-fill px-4 py-3 whitespace-pre-wrap">{text}</p>
      </Line>
    )
  }
  if (part.type === 'lookup')
    return <Line icon={<Search size={14} />} name={t('step_find')} ms={part.ms} detail={part.text ? t('step_lookup', { text: part.text }) : t('step_lookup_all')} />
  if (part.type === 'report')
    return <Line icon={<FileText size={14} />} name={t('step_report')} ms={part.ms} detail={part.title} />
  if (part.error)
    return <Line bad icon={<AlertTriangle size={14} />} name={t('step_failed')} ms={part.ms} detail={part.error.message} />
  const detail = [nameOf(part, model), scopeOf(part, model), t('rows_n', { n: part.rows.length })].filter(Boolean).join(' · ')
  return (
    <Line icon={<Database size={14} />} name={t(part.file ? 'step_combine' : 'step_query')} ms={part.ms} detail={detail}>
      {part.rows.length > 0 && <div className="rounded-xl border bg-panel p-3 text-ink"><DataTable result={part} pageSize={8} /></div>}
    </Line>
  )
}

function Clock({ started, name }: { started: number; name: Key | null }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const n = Math.floor((now - started) / 1000)
  return <p className="working text-sm text-muted">{t(name ?? (n > 1 ? 'working_seconds' : 'working'), { n })}…</p>
}
