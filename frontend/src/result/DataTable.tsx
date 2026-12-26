import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { Result, Row, Value } from '../api'
import { t } from '../i18n'
import { cx, IconButton } from '../ui'
import { Delta } from './Delta'
import { columnLabel, formatCell, isMeasure } from './format'

export function DataTable({ result, pageSize = 10, before, whole, picked, onPick }: {
  result: Result; pageSize?: number; before?: Row[]; whole?: boolean; picked?: Value[]; onPick?: (value: Value) => void
}) {
  // A table of one kind of thing can be compared, and clicked to filter by a row.
  const keys = result.columns.filter((c) => !isMeasure(c))
  const key = keys.length === 1 ? keys[0]!.name : undefined
  const earlier = useMemo(() => new Map(key ? before?.map((r) => [r[key], r]) : []), [before, key])
  const [sort, setSort] = useState<{ name: string; desc: boolean } | null>(null)
  const [page, setPage] = useState(0)
  const rows = useMemo(() => {
    if (!sort) return result.rows
    const sign = sort.desc ? -1 : 1
    return result.rows.toSorted((a, b) => {
      const [x, y] = [a[sort.name], b[sort.name]]
      if (x === y) return 0
      if (x === null || x === undefined) return 1
      if (y === null || y === undefined) return -1
      if (typeof x === 'number' && typeof y === 'number') return (x - y) * sign
      return String(x).localeCompare(String(y)) * sign
    })
  }, [result.rows, sort])
  const pages = Math.ceil(rows.length / pageSize)
  const now = Math.min(page, pages - 1)

  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-muted">
              {result.columns.map((c) => {
                const on = sort?.name === c.name
                const Arrow = on && !sort.desc ? ArrowUp : ArrowDown
                return (
                  <th
                    key={c.name}
                    scope="col"
                    aria-sort={on ? (sort.desc ? 'descending' : 'ascending') : undefined}
                    className={cx('pr-6 pb-1 font-medium whitespace-nowrap last:pr-1', isMeasure(c) ? 'text-right' : 'text-left')}
                  >
                    <button
                      type="button"
                      className="group inline-flex min-h-8 items-center gap-1 hover:text-ink"
                      onClick={() => (setSort({ name: c.name, desc: on ? !sort.desc : isMeasure(c) }), setPage(0))}
                    >
                      {columnLabel(c)}
                      <Arrow size={13} className={on ? '' : 'opacity-0 group-hover:opacity-50'} />
                    </button>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {rows.slice(now * pageSize, (now + 1) * pageSize).map((row, i) => (
              <tr key={i} className={cx('border-t', key && !!picked?.length && !picked.includes(row[key]!) && 'opacity-40')}>
                {result.columns.map((c) => (
                  <td
                    key={c.name}
                    className={cx('py-2 pr-6 last:pr-1', isMeasure(c) && 'text-right font-medium whitespace-nowrap tabular-nums')}
                  >
                    {onPick && c.name === key && row[key] !== null ? (
                      <button type="button" onClick={() => onPick(row[key]!)} className="text-left underline-offset-4 hover:underline">{formatCell(row[key], c, row)}</button>
                    ) : (
                      formatCell(row[c.name], c, row, whole)
                    )}
                    {isMeasure(c) && key && earlier.has(row[key]!) && (
                      <div className="text-xs font-normal"><Delta now={row[c.name]} before={earlier.get(row[key]!)![c.name]} column={c} /></div>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(pages > 1 || result.truncated) && (
        <div className="flex items-center justify-between gap-4 text-[13px] text-muted">
          <span>{t('rows_n', { n: rows.length })}{result.truncated && ` · ${t('truncated')}`}</span>
          {pages > 1 && (
            <span className="no-print flex items-center gap-1">
              <IconButton label={t('previous')} disabled={now === 0} onClick={() => setPage(now - 1)}><ChevronLeft size={16} /></IconButton>
              {t('page_of', { page: now + 1, pages })}
              <IconButton label={t('next')} disabled={now >= pages - 1} onClick={() => setPage(now + 1)}><ChevronRight size={16} /></IconButton>
            </span>
          )}
        </div>
      )}
    </div>
  )
}
