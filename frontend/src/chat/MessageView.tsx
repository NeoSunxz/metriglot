import { ChevronRight, Copy, FileText, Pencil, RefreshCw, Square, ThumbsDown, ThumbsUp } from 'lucide-react'
import { memo, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api, type Message, type Result } from '../api'
import { count, t } from '../i18n'
import { describeQuery } from '../result/format'
import { ResultCard } from '../result/ResultCard'
import { Button, copyText, cx, failed, IconButton, INPUT, Modal, toast, useMe } from '../ui'
import { Process } from './Process'
import { rate } from './threads'

export const Question = memo(function Question({ message, onEdit }: {
  message: Message; onEdit?: (text: string) => void
}) {
  const [text, setText] = useState<string | null>(null)
  if (text !== null)
    return (
      <form
        className="ml-auto flex w-full max-w-2xl flex-col gap-2"
        onSubmit={(e) => (e.preventDefault(), setText(null), text.trim() && onEdit!(text.trim()))}
      >
        <textarea autoFocus rows={3} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} aria-label={t('your_question')} className={cx(INPUT, 'py-2')} />
        <div className="flex justify-end gap-2">
          <Button small onClick={() => setText(null)}>{t('cancel')}</Button>
          <Button small look="primary" type="submit">{t('send')}</Button>
        </div>
      </form>
    )
  return (
    <div className="group flex items-center justify-end gap-1">
      {onEdit && (
        <IconButton label={t('edit')} className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100" onClick={() => setText(message.content)}>
          <Pencil size={15} />
        </IconButton>
      )}
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-accent px-4 py-2.5 wrap-anywhere whitespace-pre-wrap text-on-accent sm:max-w-[70%]">
        {message.content}
      </p>
    </div>
  )
})

export const Answer = memo(function Answer({ message, thread, onAgain }: {
  message: Message; thread: string; onAgain?: () => void
}) {
  const { model } = useMe()
  const { parts, status } = message
  const last = parts.findLastIndex((p) => p.type !== 'text' && p.type !== 'error')
  const steps = parts.slice(0, last + 1)
  const text = parts.slice(last + 1).map((p) => (p.type === 'text' ? p.text : '')).join('')
  const error = parts.find((p) => p.type === 'error')
  const results = parts.filter((p) => p.type === 'query' && !p.error) as Result[]
  const [picked, setPicked] = useState<number | null>(null)
  const index = picked ?? results.length - 1
  const result = results[index]
  const running = status === 'streaming'
  const report = parts.findLast((p) => p.type === 'report')

  return (
    <article className="flex min-w-0 flex-col gap-3">
      <Process message={message} steps={steps} />
      {text && (
        <div className="prose-answer max-w-3xl leading-relaxed wrap-anywhere">
          <Markdown remarkPlugins={[remarkGfm]} disallowedElements={['img']} components={{ a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer" className="text-accent underline">{children}</a> }}>
            {text}
          </Markdown>
        </div>
      )}
      {error?.type === 'error' && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl bg-warn-soft px-4 py-3 text-sm text-warn">
          <span className="flex-1">{error.error.message}</span>
          {onAgain && <Button small onClick={onAgain}>{t('try_again')}</Button>}
        </div>
      )}
      {report?.type === 'report' && !running && (
        <a href={`#/reports/${report.id}`} className="flex max-w-xl items-center gap-4 rounded-2xl border bg-panel p-4 transition-colors hover:border-accent">
          <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-soft text-accent"><FileText size={22} /></span>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold wrap-anywhere">{report.title}</span>
            <span className="text-[13px] text-muted">{t('open_report')}</span>
          </span>
          <ChevronRight size={18} className="shrink-0 text-muted" />
        </a>
      )}
      {result && !running && !report && (
        <div className="flex flex-col gap-2">
          {results.length > 1 && (
            <div className="no-print flex flex-wrap gap-1.5">
              {results.map((r, i) => (
                <button
                  key={i}
                  type="button"
                  aria-pressed={i === index}
                  title={describeQuery(r.request, model)}
                  onClick={() => setPicked(i)}
                  className={cx('max-w-60 truncate rounded-full border px-3 py-1 text-[13px]', i === index ? 'border-accent bg-soft text-accent-strong' : 'bg-panel text-muted hover:text-ink')}
                >
                  {i + 1}. {describeQuery(r.request, model)}
                </button>
              ))}
            </div>
          )}
          <ResultCard key={index} result={result} />
        </div>
      )}
      {status === 'stopped' && (
        <p className="flex items-center gap-2 text-[13px] text-muted"><Square size={12} fill="currentColor" />{t('stopped')}</p>
      )}
      {message.cut_off && <p className="text-[13px] text-warn">{t('cut_off')}</p>}
      {!running && (
        <div className="no-print -ml-2 flex flex-wrap items-center gap-0.5 text-[13px] text-muted">
          {text && <IconButton label={t('copy')} onClick={() => copyText(text.replaceAll('**', ''))}><Copy size={15} /></IconButton>}
          {onAgain && !error && <IconButton label={t('ask_again')} onClick={onAgain}><RefreshCw size={15} /></IconButton>}
          {message.id !== null && status === 'done' && <Rating message={message} thread={thread} />}
          {!!message.usage?.output && (
            <span className="ml-2">{t('tokens', { n: count(message.usage.input + message.usage.output) })}</span>
          )}
        </div>
      )}
    </article>
  )
})

function Rating({ message, thread }: { message: Message; thread: string }) {
  const [asking, setAsking] = useState(false)
  const [comment, setComment] = useState('')
  const now = message.rating ?? 0

  async function send(rating: number, words = '') {
    try {
      await api('feedback', { message: message.id, rating, comment: words })
      rate(thread, message.id!, rating)
      if (rating) toast(t('thanks'))
    } catch (e) {
      failed(e)
    }
  }
  return (
    <>
      <IconButton label={t('helpful')} aria-pressed={now > 0} className={cx(now > 0 && 'text-accent')} onClick={() => send(now > 0 ? 0 : 1)}>
        <ThumbsUp size={15} fill={now > 0 ? 'currentColor' : 'none'} />
      </IconButton>
      <IconButton label={t('not_helpful')} aria-pressed={now < 0} className={cx(now < 0 && 'text-warn')} onClick={() => (now < 0 ? send(0) : setAsking(true))}>
        <ThumbsDown size={15} fill={now < 0 ? 'currentColor' : 'none'} />
      </IconButton>
      {asking && (
        <Modal title={t('what_wrong')} onClose={() => setAsking(false)}>
          <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void send(-1, comment.trim()), setAsking(false))}>
            <textarea autoFocus rows={4} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} placeholder={t('what_wrong_hint')} aria-label={t('what_wrong')} className={cx(INPUT, 'py-2')} />
            <div className="flex justify-end gap-2">
              <Button onClick={() => setAsking(false)}>{t('cancel')}</Button>
              <Button look="primary" type="submit">{t('send')}</Button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}
