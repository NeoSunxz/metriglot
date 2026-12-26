import { useRef } from 'react'
import { moment, t } from '../i18n'
import { cx, personName } from '../ui'
import { describeDates } from './dates'
import { FigureView } from './FigureView'
import { Prose } from './Prose'
import type { Figure, PublicReport, Report } from './types'

/** A report to read. `aside` is the narrow one next to a conversation. */
export function ReportView({ report, shared, aside }: { report: Report | PublicReport; shared?: boolean; aside?: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const { sections, summary } = report
  const numbers = new Map<Figure, number>()
  for (const s of sections) for (const f of s.figures) numbers.set(f, numbers.size + 1)
  const about = (
    <>
      {(report.start || report.end) && <p className="text-sm font-medium text-accent">{describeDates(report.start, report.end)}</p>}
      <h1 className={cx('leading-tight font-semibold tracking-tight text-balance wrap-anywhere', aside ? 'text-2xl' : 'text-3xl sm:text-4xl')}>{report.title}</h1>
      <p className="text-sm text-muted">
        {[personName(report.author), moment(report.created_at), report.version > 1 && t('version_n', { n: report.version }), shared && t('shared')].filter(Boolean).join(' · ')}
      </p>
    </>
  )
  const body = (
    <>
      {summary && (
        <section className={cx('flex flex-col gap-3 rounded-xl bg-soft', aside ? 'p-5' : 'p-5 sm:p-7')}>
          <h2 className="text-sm font-semibold text-accent-strong">{t('summary')}</h2>
          <Prose>{summary}</Prose>
        </section>
      )}
      {!summary && !sections.length && <p className="text-muted">{t('empty_report')}</p>}
      {sections.map((s, i) => (
        <section key={i} data-section className="flex scroll-mt-20 flex-col gap-5">
          <h2 className={cx('flex gap-3 leading-snug font-semibold tracking-tight', aside ? 'text-lg' : 'text-xl sm:text-2xl')}><span className="text-accent">{i + 1}</span><span className="wrap-anywhere">{s.title}</span></h2>
          {s.text && <Prose>{s.text}</Prose>}
          {s.figures.length > 0 && (
            <div className="grid gap-8 @xl:grid-cols-2 print:grid-cols-2">
              {s.figures.map((f, at) => (
                <div key={`${f.result} ${at}`} className={cx('min-w-0', f.wide !== false && '@xl:col-span-2 print:col-span-2')}>
                  <FigureView figure={f} result={report.results[f.result]!} number={numbers.get(f)!} />
                </div>
              ))}
            </div>
          )}
        </section>
      ))}
      <footer className="border-t pt-5 text-[13px] text-muted">
        {Object.keys(report.results).length > 0 && `${t('numbers_fixed', { at: moment(report.created_at) })} `}
        {report.ai_model ? t('text_by_ai', { model: report.ai_model }) : t('text_by', { name: personName(report.author) })}
      </footer>
    </>
  )
  if (aside)
    return (
      <article className="@container flex min-w-0 flex-col gap-7 px-6 py-7">
        <header className="flex flex-col gap-2">{about}</header>
        {body}
      </article>
    )
  return (
    <div ref={box} className="mx-auto flex max-w-[1180px] items-start justify-center gap-10 px-3 py-5 sm:px-8 sm:py-8 print:p-0">
      <article className="@container w-full max-w-[860px] min-w-0 rounded-2xl border bg-panel px-5 py-8 sm:px-14 sm:py-14 print:max-w-none print:rounded-none print:border-0 print:p-0">
        <div className="flex flex-col gap-10 print:gap-8">
          <header className="flex flex-col gap-3 border-b pb-8">{about}</header>
          {body}
        </div>
      </article>
      {sections.length > 2 && (
        <nav aria-label={t('contents')} className="no-print sticky top-24 hidden w-56 shrink-0 flex-col gap-1 text-[13px] xl:flex">
          <span className="pb-1 font-medium">{t('contents')}</span>
          {sections.map((s, i) => (
            <button key={i} type="button" onClick={() => box.current!.querySelectorAll('[data-section]')[i]!.scrollIntoView({ behavior: 'smooth' })} className="flex gap-2 rounded-md py-1 text-left text-muted hover:text-ink">
              <span className="w-4 shrink-0 text-accent">{i + 1}</span>{s.title}
            </button>
          ))}
        </nav>
      )}
    </div>
  )
}
