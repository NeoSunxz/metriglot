import { Copy, FileText, PanelRightOpen, Pencil, RefreshCw, Square, Star, ThumbsDown, ThumbsUp } from 'lucide-react'
import { Fragment, memo, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api, type Attached, type Message, type Result, type View } from '../api'
import { count, t } from '../i18n'
import { nameOf } from '../result/format'
import { ResultCard } from '../result/ResultCard'
import { Button, copyText, cx, failed, IconButton, INPUT, Modal, toast, useMe } from '../ui'
import { keepFavorite, useFavorites } from './favorites'
import { Files } from './Files'
import { plain, split } from './marks'
import { Process } from './Process'
import { rate } from './threads'

export const Question = memo(function Question({ message, onEdit }: {
  message: Message; onEdit?: (text: string) => void
}) {
  const [text, setText] = useState<string | null>(null)
  const kept = useFavorites().some((f) => f.text === message.content.trim())
  const files = message.parts as Attached[]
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
    <div className="group flex flex-col items-end gap-2">
      <Files files={files} />
      <div className="flex w-full items-center justify-end gap-1">
        <IconButton label={t(kept ? 'favorite_off' : 'favorite_on')} aria-pressed={kept} className={cx(kept ? 'text-accent' : 'opacity-0 group-hover:opacity-100 focus-visible:opacity-100 max-md:opacity-100')} onClick={() => void keepFavorite(message.content.trim(), !kept)}>
          <Star size={15} fill={kept ? 'currentColor' : 'none'} />
        </IconButton>
        {onEdit && (
          <IconButton label={t('edit')} className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100" onClick={() => setText(message.content)}>
            <Pencil size={15} />
          </IconButton>
        )}
        <p className="max-w-[85%] rounded-[22px] rounded-br-md bg-fill px-4 py-2.5 wrap-anywhere whitespace-pre-wrap">
          {message.content}
        </p>
      </div>
    </div>
  )
})

export const Answer = memo(function Answer({ message, thread, onAgain, onReport }: {
  message: Message; thread: string; onAgain?: () => void; onReport: (id: string) => void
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
  // The answer says where its results belong. Older answers do not, and neither do some models.
  const pieces = split(text)
  const shown = pieces.some((p) => p.result && named(p.result))

  function named(name: string) {
    return parts.find((p) => p.type === 'query' && !p.error && p.name === name) as Result | undefined
  }

  return (
    <article className="flex min-w-0 flex-col gap-3">
      <Process message={message} steps={steps} />
      {pieces.map((p, i) => {
        const found = p.result && named(p.result)
        return (
          <Fragment key={i}>
            {p.text && <Words>{p.text}</Words>}
            {found && <ResultCard result={found} view={p.view as View | undefined} />}
          </Fragment>
        )
      })}
      {error?.type === 'error' && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl bg-warn-soft px-4 py-3 text-sm text-warn">
          <span className="flex-1">{error.error.message}</span>
          {onAgain && <Button small onClick={onAgain}>{t('try_again')}</Button>}
        </div>
      )}
      {report?.type === 'report' && !running && (
        <button type="button" onClick={() => onReport(report.id)} className="flex max-w-xl items-center gap-4 rounded-2xl border bg-panel p-4 text-left transition-colors hover:border-accent">
          <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-soft text-accent"><FileText size={22} /></span>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold wrap-anywhere">{report.title}</span>
            <span className="text-[13px] text-muted">{t('open_report')}</span>
          </span>
          <PanelRightOpen size={18} className="shrink-0 text-muted" />
        </button>
      )}
      {result && !running && !report && !shown && (
        <div className="flex flex-col gap-2">
          {results.length > 1 && (
            <div className="no-print flex flex-wrap gap-1.5">
              {results.map((r, i) => (
                <button
                  key={i}
                  type="button"
                  aria-pressed={i === index}
                  title={nameOf(r, model)}
                  onClick={() => setPicked(i)}
                  className={cx('max-w-60 truncate rounded-full border px-3 py-1 text-[13px]', i === index ? 'border-accent bg-soft text-accent-strong' : 'bg-panel text-muted hover:text-ink')}
                >
                  {i + 1}. {nameOf(r, model)}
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
          {text && <IconButton label={t('copy')} onClick={() => copyText(plain(text))}><Copy size={15} /></IconButton>}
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

const Words = memo(function Words({ children }: { children: string }) {
  return (
    <div className="prose-answer leading-relaxed wrap-anywhere">
      <Markdown remarkPlugins={[remarkGfm]} disallowedElements={['img']} components={{ a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer" className="text-accent underline">{children}</a> }}>
        {children}
      </Markdown>
    </div>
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
