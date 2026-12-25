import type { Column, Result, Row, View } from '../api'
import { columnLabel, formatCell, formatNumber, isMeasure, isTime } from './format'

const MAX_SERIES = 8
const MAX_BARS = 30

export interface Shape {
  measures: Column[]
  time?: Column
  dimensions: Column[]
  /** A currency column with several values. Its amounts never share one chart. */
  currency?: Column
  currencies: string[]
}

export function shapeOf(result: Result): Shape {
  const measures = result.columns.filter(isMeasure)
  const time = result.columns.find(isTime)
  const rest = result.columns.filter((c) => !isMeasure(c) && !isTime(c))
  const names = new Set(measures.map((m) => m.currency_field))
  const currency = rest.find((c) => names.has(c.name))
  const currencies = currency
    ? [...new Set(result.rows.map((r) => String(r[currency.name] ?? '')))].sort()
    : []
  return { measures, time, dimensions: rest.filter((c) => c !== currency), currency, currencies }
}

export function viewsOf(result: Result): View[] {
  const { measures, time, dimensions } = shapeOf(result)
  // Totals in different currencies cannot be compared, so they are only listed.
  const axis = time ?? dimensions[0]
  if (!axis || !measures.length || result.rows.length < 2) return ['table']
  if (time) return ['line', 'area', 'bar', 'table']
  const first = measures[0]!
  const parts =
    dimensions.length === 1 &&
    first.format !== 'percent' &&
    result.rows.length <= 10 &&
    result.rows.every((r) => Number(r[first.name]) >= 0)
  return parts ? ['bar', 'pie', 'table'] : ['bar', 'table']
}

export interface ChartData {
  categories: string[]
  series: { name: string; values: (number | null)[] }[]
  /** How many groups are only in the table. */
  hidden: number
  dated?: boolean
  format: (value: number, compact?: boolean) => string
}

export function chartData(result: Result, measure: Column, currency: string | null): ChartData {
  const shape = shapeOf(result)
  const split = shape.currency
  const rows = split && currency !== null
    ? result.rows.filter((r) => String(r[split.name] ?? '') === currency)
    : result.rows
  const [axis, ...others] = shape.time
    ? [shape.time, ...shape.dimensions]
    : shape.dimensions

  const category = (r: Row) => String(r[axis!.name] ?? '')
  const group = (r: Row) => others.map((c) => formatCell(r[c.name], c)).join(' · ')
  let keys = [...new Set(rows.map(category))]
  if (shape.time) keys.sort()
  let hidden = 0
  if (!shape.time && keys.length > MAX_BARS) {
    hidden = keys.length - MAX_BARS
    keys = keys.slice(0, MAX_BARS)
  }

  // Without a second dimension, measures of the same kind can share the axis.
  const together = others.length
    ? [measure]
    : shape.measures.filter((m) => m.format === measure.format)
  const size = new Map<string, number>()
  const cells = new Map<string, number | null>()
  for (const r of rows) {
    for (const m of together) {
      const name = others.length ? group(r) : columnLabel(m)
      const value = r[m.name]
      const number = typeof value === 'number' ? value : null
      cells.set(`${name}\u0000${category(r)}`, number)
      size.set(name, (size.get(name) ?? 0) + Math.abs(number ?? 0))
    }
  }
  let names = [...size.keys()]
  if (names.length > MAX_SERIES) {
    names = names.sort((a, b) => size.get(b)! - size.get(a)!)
    hidden += names.length - MAX_SERIES
    names = names.slice(0, MAX_SERIES)
  }
  const label = new Map(rows.map((r) => [category(r), formatCell(r[axis!.name], axis!)]))
  const sample = rows[0]
  return {
    categories: keys.map((k) => label.get(k) ?? k),
    series: names.map((name) => ({
      name,
      values: keys.map((k) => cells.get(`${name}\u0000${k}`) ?? null),
    })),
    hidden,
    dated: !!shape.time,
    format: (value, compact) => formatNumber(value, measure, sample, compact),
  }
}
