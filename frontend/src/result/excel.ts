import { apiFile, type Column, type Result, type Value } from '../api'
import { failed } from '../ui'
import { columnLabel, download, formatCell, isMeasure, isTime } from './format'
import { pivotOf } from './shape'

const kind = (c: Column) => (isMeasure(c) ? c.format! : isTime(c) || c.type === 'date' ? 'date' : 'text')
const heading = (c: Column) => (c.format === 'currency' && c.currency ? `${columnLabel(c)} (${c.currency})` : columnLabel(c))
const known = (value: Value | undefined, c: Column) => c.values?.[String(value)] ?? value ?? null

/** What the page shows, with numbers that Excel can calculate with. */
export async function saveExcel(title: string, result: Result, pivoted?: Column) {
  let columns = result.columns.map((c) => ({ label: heading(c), format: kind(c) }))
  let rows = result.rows.map((r) => result.columns.map((c) => known(r[c.name], c)))
  if (pivoted) {
    const { side, top, rows: down, columns: across, cells } = pivotOf(result)
    columns = [
      ...side.map((c) => ({ label: columnLabel(c), format: kind(c) })),
      ...across.map(([, value]) => ({ label: formatCell(value, top), format: pivoted.format! })),
    ]
    rows = down.map(([row, names]) => [
      ...names.map((n, i) => known(n, side[i]!)),
      ...across.map(([key]) => cells.get(`${row}\u0000${key}`)?.[pivoted.name] ?? null),
    ])
  }
  try {
    download(`${title}.xlsx`, await apiFile('excel', { title: title.slice(0, 200), columns, rows }))
  } catch (e) {
    failed(e)
  }
}
