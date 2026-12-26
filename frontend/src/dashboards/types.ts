import type { ApiError, Field, Measure, QueryRequest, Result, Row, Value, View } from '../api'

export const WIDTHS = [2, 3, 4, 6, 8, 12] as const
export type Width = (typeof WIDTHS)[number]

export interface Item {
  title: string
  request: QueryRequest
  view?: View | null
  width?: Width
  tall?: boolean
}

export interface Choice {
  field: string
  values?: Value[]
  /** Clicked in a chart, not chosen in the bar. */
  picked?: boolean
}

export const PERIODS = [
  'last_7', 'last_30', 'last_90', 'month', 'last_month', 'quarter', 'last_quarter', 'year', 'last_year', 'custom', 'own',
] as const
export const COMPARES = ['none', 'previous', 'year'] as const

export interface Settings {
  period?: (typeof PERIODS)[number]
  start?: string
  end?: string
  compare?: (typeof COMPARES)[number]
  filters?: Choice[]
}

export interface DashboardEntry {
  id: string
  title: string
  author: string
  shared: boolean
  mine: boolean
  updated_at: string
  items: number
}

export interface Dashboard extends Omit<DashboardEntry, 'items'> {
  items: Item[]
  settings: Settings
}

export type CardResult = { ignored: string[]; before?: Row[]; trend?: Row[] } & (Result | { error: ApiError })

export interface Numbers {
  dates: { start: string | null; end: string | null }
  before: { start: string; end: string } | null
  results: CardResult[]
}

export const widthOf = (item: Item): Width => item.width ?? (item.view === 'number' ? 2 : 6)

/** Fields that can split or filter all of these measures, except points in time. */
export function sharedFields(measures: string[], all: { measures: Measure[]; fields: Field[]; lookups: string[] }): Field[] {
  const reach = measures.map((id) => all.measures.find((m) => m.id === id)?.fields ?? [])
  const fits = all.fields.filter((f) => !/^(date|timestamp)/.test(f.type) && reach.every((r) => r.includes(f.id)))
  const rank = (f: Field) => (all.lookups.includes(f.id.split('.')[0] ?? '') ? 0 : 1)
  return fits.toSorted((a, b) => rank(a) - rank(b))
}
