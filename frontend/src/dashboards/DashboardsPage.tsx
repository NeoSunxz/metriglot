import { Plus } from 'lucide-react'
import { api } from '../api'
import { moment, t } from '../i18n'
import { go } from '../router'
import { Badge, Button, Card, Loaded, Page, personName, useLoad } from '../ui'
import type { DashboardEntry } from './types'

export function DashboardsPage() {
  const state = useLoad(() => api<{ dashboards: DashboardEntry[] }>('dashboards'), '')
  const add = <Button look="primary" onClick={() => go('dashboards/new')}><Plus size={16} />{t('new_dashboard')}</Button>
  return (
    <Page title={t('dashboards')} lead={t('dashboards_lead')} actions={add}>
      <Loaded state={state}>
        {({ dashboards }) =>
          dashboards.length ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {dashboards.map((d) => (
                <a key={d.id} href={`#/dashboards/${d.id}`} className="flex flex-col gap-2 rounded-2xl border bg-panel p-5 transition-colors hover:border-accent">
                  <span className="flex items-start justify-between gap-2">
                    <span className="font-semibold wrap-anywhere">{d.title}</span>
                    {d.shared && <Badge tone="good">{t('shared')}</Badge>}
                  </span>
                  <span className="text-[13px] text-muted">
                    {t('cards_n', { n: d.items })}
                    {!d.mine && d.author && ` · ${t('by_author', { name: personName(d.author) })}`}
                  </span>
                  <span className="text-[13px] text-muted">{t('updated', { at: moment(d.updated_at) })}</span>
                </a>
              ))}
            </div>
          ) : (
            <Card className="flex flex-col items-center gap-3 py-12 text-center">
              <strong>{t('no_dashboards')}</strong>
              <p className="text-sm text-muted">{t('no_dashboards_lead')}</p>
              {add}
            </Card>
          )
        }
      </Loaded>
    </Page>
  )
}
