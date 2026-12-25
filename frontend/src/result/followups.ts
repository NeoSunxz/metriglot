import type { Field, Me, Result } from '../api'
import { t } from '../i18n'
import { shapeOf } from './shape'

/** Useful next questions, made from what was just asked. Costs no AI request. */
export function followUps(result: Result, model: Me['model']): string[] {
  const measure = model.measures.find((m) => m.id === result.request.measures[0])
  if (!measure) return []
  const used = new Set(result.request.dimensions ?? [])
  const out: string[] = []
  const { dimensions } = shapeOf(result)
  const first = dimensions[0]
  const top = first && result.rows[0]?.[first.name]
  if (typeof top === 'string' && result.rows.length > 1 && measure.supports_time)
    out.push(t('follow_only', { value: top, measure: measure.label }))
  if (measure.supports_time && !result.request.time?.grain)
    out.push(t('follow_month', { measure: measure.label }))
  for (const f of splits(measure.fields, model)) {
    if (out.length >= 3) break
    if (!used.has(f.id)) out.push(t('follow_by', { field: f.label, measure: measure.label }))
  }
  if (result.request.time?.grain) out.push(t('follow_why', { measure: measure.label }))
  return out.slice(0, 3)
}

/** Fields worth splitting by: words, not currencies, and not from the table of events itself. */
export function splits(ids: string[], model: Me['model']): Field[] {
  const currencies = new Set(model.measures.map((m) => m.currency_field))
  const table = (id: string) => id.split('.')[0]
  const events = new Set(
    model.fields.filter((f) => /^(date|timestamp)/.test(f.type)).map((f) => table(f.id)),
  )
  return ids
    .map((id) => model.fields.find((f) => f.id === id))
    .filter((f) => f?.type === 'string' && !currencies.has(f.id) && !events.has(table(f.id))) as Field[]
}

export function starters(model: Me['model']): string[] {
  const out: string[] = []
  const dated = model.measures.filter((m) => m.supports_time)
  const [first, second] = dated
  const ratio = dated.find((m) => m.format === 'percent')
  if (first) out.push(t('start_month', { measure: first.label }))
  if (second) {
    const by = splits(second.fields, model)[0]
    if (by) out.push(t('start_top', { measure: second.label, field: by.label }))
  }
  if (ratio) {
    const by = splits(ratio.fields, model)
    const field = by.at(-1)
    if (field) out.push(t('start_top', { measure: ratio.label, field: field.label }))
    out.push(t('start_why', { measure: ratio.label }))
  }
  return out
}
