import { useState } from 'react'
import { t } from '../i18n'
import { splits } from '../result/followups'
import { Badge, Button, Card, Empty, Input, Page, useMe } from '../ui'

export function DictionaryPage() {
  const { model, label } = useMe()
  const [filter, setFilter] = useState('')
  const words = filter.trim().toLowerCase()
  const fits = (x: { label: string; description?: string }) =>
    `${x.label} ${x.description ?? ''}`.toLowerCase().includes(words)
  const names = (formula: string) =>
    formula.replace(/\[(\w+)\]/g, (_, id) => model.measures.find((m) => m.id === id)?.label ?? id)
  const measures = model.measures.filter(fits)
  const fields = model.fields.filter(fits)
  const tables = [...new Set(fields.map((f) => f.table))]
  return (
    <Page title={t('dictionary')} lead={`${label} · ${t('dictionary_lead')}`}>
      <Input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t('search_dictionary')} aria-label={t('search_dictionary')} className="max-w-md" />
      <h2 className="font-semibold">{t('measures')}</h2>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {measures.map((m) => {
          const by = splits(m.fields, model)
          const question = by[0]
            ? t('follow_by', { measure: m.label, field: by[0].label })
            : t('follow_month', { measure: m.label })
          return (
            <Card key={m.id} className="flex flex-col gap-2 text-sm">
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-base font-semibold">{m.label}</h3>
                <Button small onClick={() => (window.location.hash = `/ask/${encodeURIComponent(question)}`)}>{t('ask_this')}</Button>
              </div>
              {m.description && <p className="text-muted">{m.description}</p>}
              {m.formula && <p className="text-muted">{t('formula')}: {names(m.formula)}</p>}
              {by.length > 0 && (
                <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-1" title={t('split_by')}>
                  {by.map((f) => <Badge key={f.id}>{f.label}</Badge>)}
                </div>
              )}
            </Card>
          )
        })}
      </div>
      {tables.length > 0 && <h2 className="font-semibold">{t('fields')}</h2>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {tables.map((table) => (
          <Card key={table} className="text-sm">
            <h3 className="mb-2 text-base font-semibold">{table}</h3>
            <dl className="flex flex-col gap-2">
              {fields.filter((f) => f.table === table).map((f) => (
                <div key={f.id}>
                  <dt>{f.label}</dt>
                  {f.description && <dd className="text-[13px] text-muted">{f.description}</dd>}
                  {f.values && <dd className="text-[13px] text-muted">{examples(Object.values(f.values))}</dd>}
                </div>
              ))}
            </dl>
          </Card>
        ))}
      </div>
      {!measures.length && !fields.length && <Empty>{t('no_match')}</Empty>}
    </Page>
  )
}

const examples = (values: string[]) => values.slice(0, 8).join(' · ') + (values.length > 8 ? ' …' : '')
