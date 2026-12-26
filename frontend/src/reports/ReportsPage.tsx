import { FileText, Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { moment, t } from '../i18n'
import { Badge, Button, Card, Loaded, Page, personName, useLoad } from '../ui'
import { describeDates } from './dates'
import type { ReportEntry } from './types'
import { WriteReport } from './WriteReport'

export function ReportsPage() {
  const state = useLoad(() => api<{ reports: ReportEntry[] }>('reports'), '')
  const [writing, setWriting] = useState(false)
  const add = <Button look="primary" onClick={() => setWriting(true)}><Plus size={16} />{t('write_report')}</Button>
  return (
    <Page title={t('reports')} lead={t('reports_lead')} actions={add}>
      <Loaded state={state}>
        {({ reports }) =>
          reports.length ? (
            <div className="flex flex-col gap-3">
              {reports.map((r) => (
                <a key={r.id} href={`#/reports/${r.id}`} className="flex gap-4 rounded-2xl border bg-panel p-5 transition-colors hover:border-accent">
                  <span className="hidden size-11 shrink-0 items-center justify-center rounded-xl bg-soft text-accent sm:flex"><FileText size={22} /></span>
                  <span className="flex min-w-0 flex-1 flex-col gap-1.5">
                    <span className="flex items-start justify-between gap-2">
                      <span className="text-base font-semibold wrap-anywhere">{r.title}</span>
                      {r.shared && <Badge tone="good">{t('shared')}</Badge>}
                    </span>
                    {r.summary && <span className="line-clamp-2 text-sm text-muted">{plain(r.summary)}</span>}
                    <span className="text-[13px] text-muted">
                      {[describeDates(r.start, r.end), !r.mine && r.author && t('by_author', { name: personName(r.author) }), t('written', { at: moment(r.created_at) })].filter(Boolean).join(' · ')}
                    </span>
                  </span>
                </a>
              ))}
            </div>
          ) : (
            <Card className="flex flex-col items-center gap-3 py-12 text-center">
              <strong>{t('no_reports')}</strong>
              <p className="max-w-md text-sm text-muted">{t('no_reports_lead')}</p>
              {add}
            </Card>
          )
        }
      </Loaded>
      {writing && <WriteReport onClose={() => setWriting(false)} />}
    </Page>
  )
}

const plain = (text: string) => text.replace(/^\s*([-*]|\d+\.)\s+/gm, '').replaceAll('**', '')
