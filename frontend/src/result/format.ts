import type { Column, Field, Measure, QueryRequest, Result, Row, Value } from '../api'
import { language, t } from '../i18n'

export const isMeasure = (c: Column) => c.format !== undefined
export const isTime = (c: Column) => c.grain !== undefined

export const columnLabel = (c: Column) => c.label ?? (c.grain ? t(`grain_${c.grain}`) : c.name)

function period(value: string, grain: Column['grain']): string {
  const at = new Date(`${value.slice(0, 10)}T00:00:00Z`)
  if (Number.isNaN(at.getTime())) return value
  const show = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(language(), { ...options, timeZone: 'UTC' }).format(at)
  if (grain === 'year') return show({ year: 'numeric' })
  if (grain === 'quarter') return `${at.getUTCFullYear()} Q${Math.floor(at.getUTCMonth() / 3) + 1}`
  if (grain === 'month') return show({ year: 'numeric', month: 'short' })
  return show({ year: 'numeric', month: 'numeric', day: 'numeric' })
}

/** For axes that stay within one year. */
export const dateInYear = (value: string, grain: Column['grain']) =>
  new Intl.DateTimeFormat(language(), grain === 'month' ? { month: 'short', timeZone: 'UTC' } : { month: 'numeric', day: 'numeric', timeZone: 'UTC' })
    .format(new Date(`${value.slice(0, 10)}T00:00:00Z`))

/** `whole` leaves out the cents of larger amounts. */
export function formatNumber(value: number, column: Column, row?: Row, compact = false, whole = false): string {
  const options: Intl.NumberFormatOptions = { maximumFractionDigits: 2 }
  if (compact && Math.abs(value) >= 10_000 && column.format !== 'percent') {
    options.notation = 'compact'
    options.maximumFractionDigits = 1
  }
  if (column.format === 'percent') {
    options.style = 'percent'
    options.maximumFractionDigits = 1
    if (!compact) options.minimumFractionDigits = 1
  }
  if (column.format === 'currency') {
    const code = column.currency ?? (column.currency_field && row?.[column.currency_field])
    if (typeof code === 'string' && /^[A-Z]{3}$/.test(code)) {
      options.style = 'currency'
      options.currency = code
      if (whole && Math.abs(value) >= 1000) options.maximumFractionDigits = 0
      if (compact && Number.isInteger(value) && !options.notation) options.maximumFractionDigits = 0
      if (options.notation) options.minimumFractionDigits = 0
      // Steps of an axis: ¥1.25亿 must not become ¥1.3亿, and never ¥1亿 like the step before.
      if (options.notation && value % 10_000 === 0) options.maximumFractionDigits = 2
    }
  }
  return new Intl.NumberFormat(language(), options).format(value)
}

export function formatCell(value: Value | undefined, column: Column, row?: Row, whole = false): string {
  if (value === null || value === undefined) return '–'
  if (isMeasure(column) && typeof value === 'number') return formatNumber(value, column, row, false, whole)
  if (isTime(column)) return period(String(value), column.grain)
  const known = column.values?.[String(value)]
  if (known) return known
  if (typeof value === 'number') return new Intl.NumberFormat(language()).format(value)
  return String(value)
}

interface Names {
  measures: Measure[]
  fields: Field[]
}

/** The request in words: "Revenue by Country, Month". */
export function describeQuery(request: QueryRequest, names: Names): string {
  // Intl.ListFormat puts nothing between Chinese items, or "and" before the last one.
  const list = (items: string[]) => items.join(language().startsWith('zh') ? '、' : ', ')
  const measures = request.measures.map((id) => names.measures.find((m) => m.id === id)?.label ?? id)
  const by = (request.dimensions ?? []).map((id) => fieldLabel(id, names))
  if (request.time?.grain) by.push(t(`grain_${request.time.grain}`))
  const what = list(measures)
  return by.length ? t('query_by', { what, by: list(by) }) : what
}

export const nameOf = (result: Result, names: Names) => result.title ?? describeQuery(result.request, names)

/** Where the numbers come from: the dates and conditions, or the table they are compared with. */
export const scopeOf = (result: Result, names: Names) =>
  result.file ? t('compared_with', { file: result.file }) : describeScope(result.request, names)

export const fieldLabel = (id: string, names: Names) =>
  names.fields.find((f) => f.id === id)?.label ?? id

/** What limits the numbers: the time range and the conditions. */
export function describeScope(request: QueryRequest, names: Names): string {
  const out: string[] = []
  const { start, end } = request.time ?? {}
  if (start || end) out.push(`${start ?? '…'} – ${end ?? t('today')}`)
  const signs: Record<string, string> = { gt: '>', gte: '≥', lt: '<', lte: '≤', contains: '≈', is_null: '= –', not_null: '≠ –' }
  for (const f of request.filters ?? []) {
    const sign = f.op === 'not_in' ? `(${t('except')})` : (signs[f.op ?? 'in'] ?? '=')
    const known = names.fields.find((x) => x.id === f.field)?.values
    const values = f.values.map((v) => known?.[String(v)] ?? v)
    out.push(`${fieldLabel(f.field, names)} ${sign} ${values.join(', ')}`.trim())
  }
  return out.join(' · ')
}

export function toCsv(result: Result): string {
  const cell = (value: unknown) => {
    let text = value === null || value === undefined ? '' : String(value)
    // Spreadsheets run cells that start like a formula. Numbers may start with a minus.
    if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`
    return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
  }
  const lines = [result.columns.map((c) => cell(columnLabel(c)))]
  for (const row of result.rows) lines.push(result.columns.map((c) => cell(c.values?.[String(row[c.name])] ?? row[c.name])))
  // The mark makes Excel read the file as UTF-8.
  return '\ufeff' + lines.map((l) => l.join(',')).join('\r\n')
}

export function download(name: string, content: Blob | string) {
  const link = document.createElement('a')
  const url = typeof content === 'string' ? content : URL.createObjectURL(content)
  link.href = url
  link.download = name.replace(/[\\/:*?"<>|]/g, ' ').slice(0, 80)
  link.click()
  if (typeof content !== 'string') setTimeout(() => URL.revokeObjectURL(url), 1000)
}
