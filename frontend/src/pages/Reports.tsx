import { ArrowUp, Pencil, Printer, RefreshCw, Share2, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { api, type ApiError, type Result, type View } from '../api'
import { moment, t } from '../i18n'
import { ResultCard } from '../result/ResultCard'
import type { ReportEntry, SavedItem } from '../result/SaveToReport'
import { go } from '../router'
import { Badge, Button, Card, Confirm, failed, IconButton, Input, Loaded, Modal, Page, personName, Select, useLoad, useMe } from '../ui'

export function ReportsPage() {
  const state = useLoad(() => api<{ reports: ReportEntry[] }>('reports'), '')
  return (
    <Page title={t('reports')} lead={t('reports_lead')}>
      <Loaded state={state}>
        {({ reports }) =>
          reports.length ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {reports.map((r) => (
                <a key={r.id} href={`#/reports/${r.id}`} className="flex flex-col gap-2 rounded-2xl border bg-panel p-5 transition-colors hover:border-accent">
                  <span className="flex items-start justify-between gap-2">
                    <span className="font-semibold wrap-anywhere">{r.title}</span>
                    {r.shared && <Badge tone="good">{t('shared')}</Badge>}
                  </span>
                  <span className="text-[13px] text-muted">
                    {t('items_n', { n: r.items })}
                    {!r.mine && r.author && ` · ${t('by_author', { name: personName(r.author) })}`}
                  </span>
                  <span className="text-[13px] text-muted">{t('updated', { at: moment(r.updated_at) })}</span>
                </a>
              ))}
            </div>
          ) : (
            <Card className="flex flex-col items-center gap-3 py-12 text-center">
              <strong>{t('no_reports')}</strong>
              <p className="text-sm text-muted">{t('no_reports_lead')}</p>
              <Button look="primary" onClick={() => go('')}>{t('start_asking')}</Button>
            </Card>
          )
        }
      </Loaded>
    </Page>
  )
}

interface Report extends Omit<ReportEntry, 'items'> {
  items: SavedItem[]
  results: ({ title: string; view: View | null } & (Result | { error: ApiError }))[]
}

const PERIODS = ['saved', '30', 'month', 'quarter', 'year', 'custom'] as const
type Period = (typeof PERIODS)[number]

function dates(period: Period): { start?: string; end?: string } {
  if (period === 'saved' || period === 'custom') return {}
  const now = new Date()
  const [y, m] = [now.getFullYear(), now.getMonth()]
  const start =
    period === '30' ? new Date(y, m, now.getDate() - 29)
    : period === 'month' ? new Date(y, m, 1)
    : period === 'quarter' ? new Date(y, m - (m % 3), 1)
    : new Date(y, 0, 1)
  const day = (d: Date) => [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-')
  return { start: day(start), end: day(now) }
}

export function ReportPage({ id }: { id: string }) {
  const me = useMe()
  const [period, setPeriod] = useState<Period>('saved')
  const [custom, setCustom] = useState<{ start?: string; end?: string }>({})
  const [dialog, setDialog] = useState<'delete' | 'rename' | null>(null)
  const [title, setTitle] = useState('')
  const range = period === 'custom' ? custom : dates(period)
  const load = () => api<Report>('report/run', { id, start: range.start || undefined, end: range.end || undefined })
  const state = useLoad(load, JSON.stringify(range))
  const report = state.data

  async function save(change: Partial<Pick<Report, 'title' | 'shared' | 'items'>>) {
    const { title, shared, items } = { ...report!, ...change }
    try {
      await api('report/save', { id, title, shared, items })
      state.reload()
    } catch (e) {
      failed(e)
    }
  }
  const mayChange = report && (report.mine || me.user!.role === 'admin')
  const without = (i: number) => report!.items.filter((_, n) => n !== i)

  return (
    <Page
      title={report?.title ?? t('reports')}
      lead={report ? [report.author && t('by_author', { name: personName(report.author) }), t('updated', { at: moment(report.updated_at) })].filter(Boolean).join(' · ') : undefined}
      actions={report && (
        <>
          <div className="w-40">
            <Select aria-label={t('period')} title={t('period')} value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
              {PERIODS.map((p) => <option key={p} value={p}>{t(`period_${p}`)}</option>)}
            </Select>
          </div>
          <IconButton label={t('refresh')} className="size-10" onClick={state.reload}><RefreshCw size={17} /></IconButton>
          <IconButton label={t('print')} className="size-10" onClick={() => window.print()}><Printer size={17} /></IconButton>
          {mayChange && (
            <>
              <IconButton label={t('rename')} className="size-10" onClick={() => (setTitle(report.title), setDialog('rename'))}><Pencil size={17} /></IconButton>
              {me.user!.role !== 'guest' && (
                <Button look={report.shared ? 'primary' : 'plain'} aria-pressed={report.shared} onClick={() => save({ shared: !report.shared })}>
                  <Share2 size={16} />{t(report.shared ? 'shared' : 'share')}
                </Button>
              )}
              <IconButton label={t('remove')} className="size-10" onClick={() => setDialog('delete')}><Trash2 size={17} /></IconButton>
            </>
          )}
        </>
      )}
    >
      {period === 'custom' && (
        <div className="no-print flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-2">{t('from')}<Input type="date" value={custom.start ?? ''} onChange={(e) => setCustom({ ...custom, start: e.target.value })} /></label>
          <label className="flex items-center gap-2">{t('to')}<Input type="date" value={custom.end ?? ''} onChange={(e) => setCustom({ ...custom, end: e.target.value })} /></label>
        </div>
      )}
      <Loaded state={state}>
        {({ results, items }) => (
          <div className="grid gap-4 xl:grid-cols-2">
            {results.map((r, i) => {
              const actions = mayChange && (
                <>
                  {i > 0 && (
                    <IconButton
                      label={t('move_up')}
                      onClick={() => {
                        const order = without(i)
                        order.splice(i - 1, 0, items[i]!)
                        void save({ items: order })
                      }}
                    >
                      <ArrowUp size={16} />
                    </IconButton>
                  )}
                  <IconButton label={t('remove_result')} onClick={() => save({ items: without(i) })}><X size={17} /></IconButton>
                </>
              )
              const key = `${r.title}-${i}`
              return r.error ? (
                <Card key={key} className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="font-semibold">{r.title}</h3>
                    <p className="text-sm text-warn">{r.error.message}</p>
                  </div>
                  <div className="flex">{actions}</div>
                </Card>
              ) : (
                <ResultCard key={key} result={r} title={r.title} view={r.view} saveable={false} actions={actions} height={300} />
              )
            })}
          </div>
        )}
      </Loaded>
      {dialog === 'delete' && (
        <Confirm
          title={t('delete_report')}
          action={t('remove')}
          onClose={() => setDialog(null)}
          onConfirm={() => void api('report/delete', { id }).then(() => go('reports'), failed)}
        >
          {t('delete_report_lead')}
        </Confirm>
      )}
      {dialog === 'rename' && (
        <Modal title={t('rename')} onClose={() => setDialog(null)}>
          <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void save({ title: title.trim() }), setDialog(null))}>
            <Input autoFocus required maxLength={200} value={title} aria-label={t('report_name')} onChange={(e) => setTitle(e.target.value)} />
            <div className="flex justify-end"><Button look="primary" type="submit" disabled={!title.trim()}>{t('save')}</Button></div>
          </form>
        </Modal>
      )}
    </Page>
  )
}
