import type { Column, Result, Row, Value, View } from '../api'
import { columnLabel, dateInYear, formatCell, formatNumber, isMeasure, isTime } from './format'

const MAX_SERIES = 8
const MAX_BARS = 30
const MAX_COLUMNS = 60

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
  const { measures, time, dimensions, currency } = shapeOf(result)
  // Totals in different currencies cannot be compared, so they are only listed.
  const axis = time ?? dimensions[0]
  if (!axis || !measures.length || result.rows.length < 2) return ['table']
  const tables: View[] = dimensions.length + (time ? 1 : 0) + (currency ? 1 : 0) > 1 ? ['table', 'pivot'] : ['table']
  if (time) return ['line', 'area', 'bar', ...tables]
  const first = measures[0]!
  const parts =
    dimensions.length === 1 &&
    first.format !== 'percent' &&
    result.rows.length <= 10 &&
    result.rows.every((r) => Number(r[first.name]) >= 0)
  return parts ? ['bar', 'pie', ...tables] : ['bar', ...tables]
}

/** One group down the side, the other or the dates across. `cells` are found by both. */
export function pivotOf(result: Result) {
  const { time, dimensions, currency } = shapeOf(result)
  const groups = currency ? [...dimensions, currency] : dimensions
  const top = time ?? groups.at(-1)!
  const side = groups.filter((c) => c !== top)
  const rows = new Map<string, Value[]>()
  const columns = new Map<string, Value>()
  const cells = new Map<string, Row>()
  for (const r of result.rows) {
    const names = side.map((c) => r[c.name] ?? null)
    const row = JSON.stringify(names)
    const column = String(r[top.name])
    rows.set(row, names)
    columns.set(column, r[top.name] ?? null)
    cells.set(`${row}\u0000${column}`, r)
  }
  const across = [...columns].slice(0, MAX_COLUMNS)
  if (time) across.sort(([a], [b]) => a.localeCompare(b))
  return { side, top, rows: [...rows], columns: across, cells }
}

export interface ChartData {
  categories: string[]
  /** The stored values behind the categories, to filter by them. */
  keys: string[]
  /** `slot` is the place in the palette. A name keeps its colour when others are filtered out. */
  series: { name: string; key: string; slot: number; values: (number | null)[] }[]
  /** The same measure in the period to compare with. */
  before?: (number | null)[]
  /** How many groups are only in the table. */
  hidden: number
  dated?: boolean
  rate?: boolean
  format: (value: number, compact?: boolean) => string
}

const taken = new Map<string, Map<string, number>>()

export function slots(kind: string, names: string[]): number[] {
  const known = taken.get(kind) ?? new Map<string, number>()
  taken.set(kind, known)
  const used = new Set<number>()
  return names.map((name) => {
    let slot = known.get(name)
    if (slot === undefined || used.has(slot)) {
      const free = [...Array(MAX_SERIES).keys()].filter((s) => !used.has(s))
      const others = new Set(known.values())
      slot = free.find((s) => !others.has(s)) ?? free[0] ?? 0
    }
    if (!known.has(name)) known.set(name, slot)
    used.add(slot)
    return slot
  })
}

export function chartData(result: Result, measure: Column, currency: string | null, before?: Row[]): ChartData {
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
  const raw = new Map<string, string>()
  const cells = new Map<string, number | null>()
  for (const r of rows) {
    for (const m of together) {
      const name = others.length ? group(r) : columnLabel(m)
      const value = r[m.name]
      const number = typeof value === 'number' ? value : null
      cells.set(`${name}\u0000${category(r)}`, number)
      raw.set(name, others.length === 1 ? String(r[others[0]!.name] ?? '') : '')
      size.set(name, (size.get(name) ?? 0) + Math.abs(number ?? 0))
    }
  }
  let names = [...size.keys()]
  if (names.length > MAX_SERIES) {
    names = names.sort((a, b) => size.get(b)! - size.get(a)!)
    hidden += names.length - MAX_SERIES
    names = names.slice(0, MAX_SERIES)
  }
  const oneYear = shape.time && new Set(keys.map((k) => k.slice(0, 4))).size === 1
  const shortDate = oneYear && shape.time!.grain !== 'year' && shape.time!.grain !== 'quarter' ? dateInYear : null
  const label = new Map(rows.map((r) => [category(r), shortDate && r[axis!.name] ? shortDate(String(r[axis!.name]), axis!.grain) : formatCell(r[axis!.name], axis!)]))
  const sample = rows[0]
  const colours = others.length ? slots(others.map((c) => c.name).join(), names) : names.map((_, i) => i)
  let earlier: ChartData['before']
  if (before && !others.length && together.length === 1) {
    const value = (r?: Row) => (typeof r?.[measure.name] === 'number' ? (r[measure.name] as number) : null)
    // Months and days are compared by their position, names by themselves.
    const ordered = before.toSorted((a, b) => category(a).localeCompare(category(b)))
    earlier = keys.map((k, i) => value(shape.time ? ordered[i] : before.find((r) => category(r) === k)))
  }
  return {
    keys,
    before: earlier,
    categories: keys.map((k) => label.get(k) ?? k),
    series: names.map((name, i) => ({
      name,
      key: raw.get(name) ?? '',
      slot: colours[i]!,
      values: keys.map((k) => cells.get(`${name}\u0000${k}`) ?? null),
    })),
    hidden,
    dated: !!shape.time,
    rate: measure.format === 'percent',
    format: (value, compact) => formatNumber(value, measure, sample, compact),
  }
}

/** Long names and rankings are easier to read next to horizontal bars. */
export const isSideways = (data: ChartData, view: View, narrow = false) =>
  view === 'bar' && !data.dated && data.series.length === 1 &&
  (data.categories.length > (narrow ? 3 : 6) || data.categories.some((c) => c.length > 10))
