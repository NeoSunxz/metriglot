import { useMemo } from 'react'
import type { Column, Result, Row } from '../api'
import { t } from '../i18n'
import { columnLabel, formatCell } from './format'
import { pivotOf } from './shape'

/** One group down the side, the other or the dates across. There are no totals: rates and counts of
 * different things cannot be added up here. */
export function PivotTable({ result, measure }: { result: Result; measure: Column }) {
  const { side, top, rows, columns, cells } = useMemo(() => pivotOf(result), [result])

  const shown = (r?: Row) => (r ? formatCell(r[measure.name], measure, r, true) : '–')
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
                  <td key={key} className="border-t py-2 pr-6 text-right font-medium whitespace-nowrap tabular-nums last:pr-1">{shown(cells.get(`${row}\u0000${key}`))}</td>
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
