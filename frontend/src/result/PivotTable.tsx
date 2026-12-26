import { useMemo } from 'react'
import type { Column, Result, Value } from '../api'
import { t } from '../i18n'
import { columnLabel, formatCell } from './format'
import { shapeOf } from './shape'

const COLUMNS = 60

/** One group down the side, the other or the dates across. There are no totals: rates and counts of
 * different things cannot be added up here. */
export function PivotTable({ result, measure }: { result: Result; measure: Column }) {
  const { side, top, rows, columns, cells } = useMemo(() => {
    const { time, dimensions, currency } = shapeOf(result)
    const groups = currency ? [...dimensions, currency] : dimensions
    const top = time ?? groups.at(-1)!
    const side = groups.filter((c) => c !== top)
    const rows = new Map<string, Value[]>()
    const columns = new Map<string, Value>()
    const cells = new Map<string, string>()
    for (const r of result.rows) {
      const names = side.map((c) => r[c.name] ?? null)
      const row = JSON.stringify(names)
      const column = String(r[top.name])
      rows.set(row, names)
      columns.set(column, r[top.name] ?? null)
      cells.set(`${row}\u0000${column}`, formatCell(r[measure.name], measure, r, true))
    }
    const across = [...columns].slice(0, COLUMNS)
    if (time) across.sort(([a], [b]) => a.localeCompare(b))
    return { side, top, rows: [...rows], columns: across, cells }
  }, [result, measure])

  return (
    <div className="flex flex-col gap-2">
      <div className="max-h-[480px] overflow-auto print:max-h-none">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-panel">
            <tr className="text-muted">
              {side.map((c) => <th key={c.name} scope="col" className="pr-6 pb-2 text-left font-medium whitespace-nowrap">{columnLabel(c)}</th>)}
              {columns.map(([key, value]) => (
                <th key={key} scope="col" className="pr-6 pb-2 text-right font-medium whitespace-nowrap last:pr-1">{formatCell(value, top)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([row, names]) => (
              <tr key={row}>
                {names.map((n, i) => <th key={i} scope="row" className="border-t py-2 pr-6 text-left font-normal">{formatCell(n, side[i]!)}</th>)}
                {columns.map(([key]) => (
                  <td key={key} className="border-t py-2 pr-6 text-right font-medium whitespace-nowrap tabular-nums last:pr-1">{cells.get(`${row}\u0000${key}`) ?? '–'}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.truncated && <p className="text-[13px] text-muted">{t('truncated')}</p>}
    </div>
  )
}
