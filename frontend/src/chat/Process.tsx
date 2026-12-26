import { AlertTriangle, ChevronDown, Database, FileText, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Message, Part } from '../api'
import { t } from '../i18n'
import { DataTable } from '../result/DataTable'
import { describeQuery, describeScope } from '../result/format'
import { cx, useMe } from '../ui'

/** How the answer was found: looked-up measures, queries and notes on the way. */
export function Process({ message, steps }: { message: Message; steps: Part[] }) {
  const running = message.status === 'streaming'
  const [open, setOpen] = useState(false)
  const queries = steps.filter((p) => p.type === 'query').length
  const s = Math.max(1, Math.round((message.ms ?? 0) / 1000))
  const list = (
    <ol className="flex flex-col gap-1.5 border-l-2 pl-4 text-sm text-muted">
      {steps.map((p, i) => <li key={i} className="min-w-0"><Step part={p} /></li>)}
    </ol>
  )
  if (running)
    return (
      <div className="flex flex-col gap-2">
        {steps.length > 0 && list}
        <Clock started={message.started!} writing={message.writing} />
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

function Step({ part }: { part: Part }) {
  const { model } = useMe()
  const [open, setOpen] = useState(false)
  if (part.type === 'text') return <p className="whitespace-pre-wrap">{part.text.trim()}</p>
  if (part.type === 'error') return null
  if (part.type === 'lookup')
    return (
      <p className="flex items-center gap-2">
        <Search size={14} className="shrink-0" />
        {part.text ? t('step_lookup', { text: part.text }) : t('step_lookup_all')}
      </p>
    )
  if (part.type === 'report')
    return <p className="flex items-center gap-2"><FileText size={14} className="shrink-0" />{t('step_report')}</p>
  if (part.error)
    return (
      <p className="flex items-start gap-2 text-warn">
        <AlertTriangle size={14} className="mt-1 shrink-0" />
        {t('step_failed', { error: part.error.message })}
      </p>
    )
  const scope = describeScope(part.request, model)
  return (
    <div className="flex flex-col gap-2">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-start gap-2 text-left hover:text-ink">
        <Database size={14} className="mt-1 shrink-0" />
        <span>
          {describeQuery(part.request, model)}
          {scope && <span className="opacity-80"> · {scope}</span>}
          <span className="opacity-80"> · {t('rows_n', { n: part.rows.length })}</span>
        </span>
      </button>
      {open && part.rows.length > 0 && (
        <div className="rounded-xl border bg-panel p-3 text-ink"><DataTable result={part} pageSize={8} /></div>
      )}
    </div>
  )
}

function Clock({ started, writing }: { started: number; writing?: boolean }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const n = Math.floor((now - started) / 1000)
  return <p className="working text-sm text-muted">{t(writing ? 'writing_seconds' : n > 1 ? 'working_seconds' : 'working', { n })}…</p>
}
