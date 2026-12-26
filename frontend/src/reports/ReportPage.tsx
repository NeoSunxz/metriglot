import {
  ArrowDown, ArrowUp, ChevronLeft, CopyPlus, FileDown, MoreHorizontal, Pencil, Plus, RefreshCw, Share2, Trash2,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../api'
import { CardEditor, type Dates } from '../dashboards/CardEditor'
import type { Item } from '../dashboards/types'
import { moment, t } from '../i18n'
import { viewsOf } from '../result/shape'
import { go } from '../router'
import { Menu, MenuItem } from '../Sidebar'
import { Button, Confirm, cx, failed, Field, IconButton, INPUT, Input, Loaded, Modal, personName, toast, useLoad, useMe } from '../ui'
import { describeDates } from './dates'
import { FigureView } from './FigureView'
import { Prose } from './Prose'
import type { Content, Figure, Report, Section, Stored } from './types'
import { WriteReport } from './WriteReport'

export function ReportPage({ id, edit }: { id: string; edit: boolean }) {
  const state = useLoad(() => api<Report>('report', { id }), id)
  if (state.data) return <Document key={state.data.updated_at} report={state.data} edit={edit} reload={state.reload} />
  return <div className="p-10"><Loaded state={state}>{() => null}</Loaded></div>
}

const contentOf = ({ title, start, end, summary, sections }: Report): Content => ({ title, start, end, summary, sections })
const moved = <T,>(list: T[], from: number, by: number): T[] => {
  const to = from + by
  if (to < 0 || to >= list.length) return list
  const order = [...list]
  const [x] = order.splice(from, 1)
  order.splice(to, 0, x!)
  return order
}

function Document({ report, edit, reload }: { report: Report; edit: boolean; reload: () => void }) {
  const me = useMe()
  const role = me.user!.role
  const [draft, setDraft] = useState<Content | null>(edit && report.mine ? contentOf(report) : null)
  const [results, setResults] = useState(report.results)
  const [dialog, setDialog] = useState<'share' | 'delete' | 'again' | 'discard' | null>(null)
  const [figure, setFigure] = useState<{ section: number; at: number | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [shared, setShared] = useState(report.shared)
  const body = useRef<HTMLDivElement>(null)
  const shown = draft ?? contentOf(report)
  const mayRemove = report.mine || role === 'admin'

  // Browsers offer the title of the page as the name of the PDF.
  useEffect(() => {
    const old = document.title
    document.title = report.title
    return () => void (document.title = old)
  }, [report.title])

  const attempt = async (work: () => Promise<void>) => {
    setBusy(true)
    try {
      await work()
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }
  const leaveEditing = () => {
    if (edit) go(`reports/${report.id}`, true)
    setDraft(null)
    setResults(report.results)
  }
  const save = () => attempt(async () => {
    const { start, end } = draft!
    await api('report/save', { ...draft!, title: draft!.title.trim(), start: start || null, end: end || null, id: report.id })
    if (edit) go(`reports/${report.id}`, true)
    toast(t('saved'))
    reload()
  })
  const share = (wanted: boolean) => attempt(async () => {
    await api('report/share', { id: report.id, shared: wanted })
    setShared(wanted)
  })
  const duplicate = () => attempt(async () => {
    const { id } = await api<{ id: string }>('report/copy', { id: report.id, title: t('copy_of', { title: report.title }).slice(0, 200) })
    toast(t('copied_report'))
    go(`reports/${id}`)
  })

  const changeSection = (i: number, change: Partial<Section>) =>
    setDraft({ ...draft!, sections: draft!.sections.map((s, n) => (n === i ? { ...s, ...change } : s)) })
  const changeFigure = (i: number, at: number, change: Partial<Figure>) =>
    changeSection(i, { figures: draft!.sections[i]!.figures.map((f, n) => (n === at ? { ...f, ...change } : f)) })

  async function addFigure(item: Item, dates: Dates) {
    const { section, at } = figure!
    setFigure(null)
    await attempt(async () => {
      const added = await api<{ name: string; result: Stored }>('report/figure', { id: report.id, request: item.request, compare: dates.compare ?? 'none' })
      setResults((r) => ({ ...r, [added.name]: added.result }))
      const { figures } = draft!.sections[section]!
      if (at !== null) changeFigure(section, at, { result: added.name, title: item.title, view: item.view })
      else changeSection(section, { figures: [...figures, { result: added.name, title: item.title, view: item.view, note: '', wide: true }] })
    })
  }

  const numbers = new Map<Figure, number>()
  for (const s of shown.sections) for (const f of s.figures) numbers.set(f, numbers.size + 1)
  const old = figure && figure.at !== null ? draft!.sections[figure.section]!.figures[figure.at]! : null
  const oldResult = old && results[old.result]
  const writer = report.ai_model ? t('text_by_ai', { model: report.ai_model }) : t('text_by', { name: personName(report.author) })

  return (
    <div ref={body} className="print-page h-full overflow-y-auto">
      <div className="no-print sticky top-0 z-20 flex flex-wrap items-center gap-2 border-b bg-panel px-4 py-2 sm:px-8">
        <a href="#/reports" className="mr-auto flex min-h-10 items-center gap-1 text-sm text-muted hover:text-ink"><ChevronLeft size={16} />{t('reports')}</a>
        {draft ? (
          <>
            <Button onClick={() => (JSON.stringify(draft) === JSON.stringify(contentOf(report)) ? leaveEditing() : setDialog('discard'))}>{t('cancel')}</Button>
            <Button look="primary" disabled={busy || !draft.title.trim() || draft.sections.some((s) => !s.title.trim())} onClick={save}>{t('save')}</Button>
          </>
        ) : (
          <>
            {report.mine
              ? <Button onClick={() => setDraft(contentOf(report))}><Pencil size={16} />{t('edit')}</Button>
              : <Button onClick={duplicate} disabled={busy}><CopyPlus size={16} />{t('make_mine_report')}</Button>}
            <Button onClick={() => window.print()}><FileDown size={16} />{t('export_pdf')}</Button>
            <Menu label={t('menu')} icon={<MoreHorizontal size={18} />}>
              {(shared ? mayRemove : report.mine && role !== 'guest') && (
                <MenuItem icon={<Share2 size={15} />} onClick={() => (shared ? share(false) : setDialog('share'))}>{t(shared ? 'unshare' : 'share')}</MenuItem>
              )}
              {me.ai && <MenuItem icon={<RefreshCw size={15} />} onClick={() => setDialog('again')}>{t('write_again')}</MenuItem>}
              {report.mine && <MenuItem icon={<CopyPlus size={15} />} onClick={duplicate}>{t('duplicate')}</MenuItem>}
              {mayRemove && <MenuItem icon={<Trash2 size={15} />} onClick={() => setDialog('delete')}>{t('remove')}</MenuItem>}
            </Menu>
          </>
        )}
      </div>

      <div className="mx-auto flex max-w-[1180px] items-start justify-center gap-10 px-3 py-5 sm:px-8 sm:py-8 print:p-0">
        <article className="flex w-full max-w-[860px] min-w-0 flex-col gap-10 rounded-2xl border bg-panel px-5 py-8 sm:px-14 sm:py-14 print:max-w-none print:rounded-none print:gap-8 print:border-0 print:p-0">
          <header className="flex flex-col gap-3 border-b pb-8">
            {draft ? (
              <>
                <Area label={t('report_name')} value={draft.title} max={200} className="text-2xl! font-semibold" onChange={(title) => setDraft({ ...draft, title })} />
                <div className="grid max-w-md grid-cols-2 gap-3">
                  <Field label={t('from')}><Input type="date" value={draft.start ?? ''} max={draft.end ?? undefined} onChange={(e) => setDraft({ ...draft, start: e.target.value || null })} /></Field>
                  <Field label={t('to')}><Input type="date" value={draft.end ?? ''} min={draft.start ?? undefined} onChange={(e) => setDraft({ ...draft, end: e.target.value || null })} /></Field>
                </div>
              </>
            ) : (
              <>
                {(report.start || report.end) && <p className="text-sm font-medium text-accent">{describeDates(report.start, report.end)}</p>}
                <h1 className="text-3xl leading-tight font-semibold tracking-tight text-balance wrap-anywhere sm:text-4xl">{report.title}</h1>
                <p className="text-sm text-muted">
                  {[personName(report.author), moment(report.created_at), shared && t('shared')].filter(Boolean).join(' · ')}
                </p>
              </>
            )}
          </header>

          {(draft || shown.summary) && (
            <section className="flex flex-col gap-3 rounded-xl bg-soft p-5 sm:p-7">
              <h2 className="text-sm font-semibold text-accent-strong">{t('summary')}</h2>
              {draft
                ? <Area label={t('summary')} value={draft.summary} max={4000} hint={t('text_hint')} onChange={(summary) => setDraft({ ...draft, summary })} />
                : <Prose>{shown.summary}</Prose>}
            </section>
          )}
          {!draft && !shown.summary && !shown.sections.length && <p className="text-muted">{t('empty_report')}</p>}

          {shown.sections.map((s, i) => (
            <section key={i} data-section className={cx('flex scroll-mt-20 flex-col gap-5', draft && 'rounded-xl border border-dashed border-accent p-4')}>
              {draft ? (
                <>
                  <div className="flex items-start gap-1">
                    <div className="flex-1"><Area label={t('section_title')} value={s.title} max={200} className="text-xl font-semibold" onChange={(title) => changeSection(i, { title })} /></div>
                    <Arrange up={i > 0} down={i < shown.sections.length - 1} onMove={(by) => setDraft({ ...draft, sections: moved(draft.sections, i, by) })} onRemove={() => setDraft({ ...draft, sections: draft.sections.filter((_, n) => n !== i) })} />
                  </div>
                  <Area label={t('section_text')} value={s.text} max={8000} onChange={(text) => changeSection(i, { text })} />
                </>
              ) : (
                <>
                  <h2 className="flex gap-3 text-xl leading-snug font-semibold tracking-tight sm:text-2xl"><span className="text-accent">{i + 1}</span><span className="wrap-anywhere">{s.title}</span></h2>
                  {s.text && <Prose>{s.text}</Prose>}
                </>
              )}
              {s.figures.length > 0 && (
                <div className="grid gap-x-8 gap-y-8 sm:grid-cols-2 print:grid-cols-2">
                  {s.figures.map((f, at) => {
                    const result = results[f.result]!
                    return (
                      <div key={`${f.result} ${at}`} className={cx('flex min-w-0 flex-col gap-3', f.wide !== false && 'sm:col-span-2 print:col-span-2')}>
                        {draft && (
                          <div className="flex flex-col gap-2 rounded-lg bg-ground p-3">
                            <div className="flex items-center gap-1">
                              <Input aria-label={t('card_title')} maxLength={200} required value={f.title} onChange={(e) => changeFigure(i, at, { title: e.target.value })} />
                              <Arrange up={at > 0} down={at < s.figures.length - 1} onMove={(by) => changeSection(i, { figures: moved(s.figures, at, by) })} onRemove={() => changeSection(i, { figures: s.figures.filter((_, n) => n !== at) })} />
                            </div>
                            <div className="flex flex-wrap items-center gap-2 text-[13px]">
                              {viewsOf(result).length > 1 && (
                                <Pick label={t('card_kind')} value={f.view && viewsOf(result).includes(f.view) ? f.view : viewsOf(result)[0]!} options={viewsOf(result).map((v) => [v, t(`view_${v}`)])} onChange={(v) => changeFigure(i, at, { view: v as Figure['view'] })} />
                              )}
                              <Pick label={t('width')} value={f.wide === false ? 'half' : 'full'} options={[['full', t('full_width')], ['half', t('half_width')]]} onChange={(v) => changeFigure(i, at, { wide: v === 'full' })} />
                              <Button small look="quiet" onClick={() => setFigure({ section: i, at })}><Pencil size={14} />{t('edit_figure')}</Button>
                            </div>
                            <Input aria-label={t('figure_note')} placeholder={t('figure_note')} maxLength={1000} value={f.note ?? ''} onChange={(e) => changeFigure(i, at, { note: e.target.value })} />
                          </div>
                        )}
                        <FigureView figure={f} result={result} number={numbers.get(f)!} />
                      </div>
                    )
                  })}
                </div>
              )}
              {draft && <Button small className="self-start" disabled={busy} onClick={() => setFigure({ section: i, at: null })}><Plus size={14} />{t('add_figure')}</Button>}
            </section>
          ))}
          {draft && (
            <Button className="self-start" disabled={shown.sections.length >= 30} onClick={() => setDraft({ ...draft, sections: [...draft.sections, { title: '', text: '', figures: [] }] })}><Plus size={16} />{t('add_section')}</Button>
          )}

          {!draft && (
            <footer className="border-t pt-5 text-[13px] text-muted">
              {Object.keys(report.results).length > 0 && `${t('numbers_fixed', { at: moment(report.created_at) })} `}{writer}
            </footer>
          )}
        </article>

        {!draft && shown.sections.length > 2 && (
          <nav aria-label={t('contents')} className="no-print sticky top-24 hidden w-56 shrink-0 flex-col gap-1 text-[13px] xl:flex">
            <span className="pb-1 font-medium">{t('contents')}</span>
            {shown.sections.map((s, i) => (
              <button key={i} type="button" onClick={() => body.current!.querySelectorAll('[data-section]')[i]!.scrollIntoView({ behavior: 'smooth' })} className="flex gap-2 rounded-md py-1 text-left text-muted hover:text-ink">
                <span className="w-4 shrink-0 text-accent">{i + 1}</span>{s.title}
              </button>
            ))}
          </nav>
        )}
      </div>

      {figure && (
        <CardEditor
          item={old && oldResult ? { title: old.title, view: old.view ?? viewsOf(oldResult)[0], request: oldResult.request } : null}
          title={t(old ? 'edit_figure' : 'add_figure')}
          dates={oldResult
            ? { start: oldResult.request.time?.start, end: oldResult.request.time?.end, compare: oldResult.compare ?? 'none' }
            : { start: draft!.start ?? undefined, end: draft!.end ?? undefined, compare: 'none' }}
          onClose={() => setFigure(null)}
          onDone={(item, dates) => void addFigure(item, dates)}
        />
      )}
      {dialog === 'again' && <WriteReport again={report.question ?? t('write_about', { what: [report.title, describeDates(report.start, report.end)].filter(Boolean).join(', ') })} onClose={() => setDialog(null)} />}
      {dialog === 'discard' && (
        <Confirm title={t('discard')} action={t('discard_do')} onClose={() => setDialog(null)} onConfirm={leaveEditing}>{t('discard_lead')}</Confirm>
      )}
      {dialog === 'delete' && (
        <Confirm title={t('delete_report')} action={t('remove')} onClose={() => setDialog(null)} onConfirm={() => void api('report/delete', { id: report.id }).then(() => go('reports'), failed)}>{t('delete_report_lead')}</Confirm>
      )}
      {dialog === 'share' && (
        <Modal title={t('share_report')} onClose={() => setDialog(null)}>
          <p className="text-sm">{t('share_report_lead')}</p>
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>{t('cancel')}</Button>
            <Button look="primary" onClick={() => (void share(true), setDialog(null))}>{t('share_do')}</Button>
          </div>
        </Modal>
      )}
    </div>
  )
}

/** Text that grows with what is in it. */
function Area({ label, value, max, hint, className, onChange }: {
  label: string; value: string; max: number; hint?: string; className?: string; onChange: (value: string) => void
}): ReactNode {
  const box = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const el = box.current!
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [value])
  return (
    <div className="flex flex-col gap-1">
      <textarea ref={box} rows={1} maxLength={max} value={value} placeholder={label} aria-label={label} onChange={(e) => onChange(e.target.value)} className={cx(INPUT, 'resize-none overflow-hidden py-2 leading-relaxed', className)} />
      {hint && <span className="text-[13px] text-muted">{hint}</span>}
    </div>
  )
}

function Arrange({ up, down, onMove, onRemove }: { up: boolean; down: boolean; onMove: (by: number) => void; onRemove: () => void }) {
  return (
    <span className="flex shrink-0">
      <IconButton label={t('move_up')} disabled={!up} onClick={() => onMove(-1)}><ArrowUp size={16} /></IconButton>
      <IconButton label={t('move_down')} disabled={!down} onClick={() => onMove(1)}><ArrowDown size={16} /></IconButton>
      <IconButton label={t('remove')} onClick={onRemove}><Trash2 size={16} /></IconButton>
    </span>
  )
}

function Pick({ label, value, options, onChange }: { label: string; value: string; options: string[][]; onChange: (v: string) => void }) {
  return (
    <label className="flex items-center gap-1.5 text-muted">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-8 rounded-lg border bg-panel px-2 text-ink">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  )
}
