import type { Result } from '../api'
import { t } from '../i18n'
import { cx } from '../ui'
import { Delta } from './Delta'
import { columnLabel, formatNumber, isMeasure } from './format'

/** The values of a single row, with their change if there is an earlier period. */
export function Numbers({ result }: { result: Result }) {
  const row = result.rows[0]
  const before = result.before?.[0]
  const measures = result.columns.filter(isMeasure)
  return (
    <div className="@container">
      <dl className={cx('grid grid-cols-2 gap-x-6 gap-y-5', measures.length % 4 ? '@lg:grid-cols-3' : '@lg:grid-cols-4')}>
        {measures.map((c) => {
          const value = row?.[c.name]
          const shown = typeof value === 'number'
          return (
            <div key={c.name} className="min-w-0 border-l-2 border-accent/30 pl-3">
              <dt className="truncate text-[13px] text-muted">{columnLabel(c)}</dt>
              <dd title={shown ? formatNumber(value, c, row) : undefined} className="text-2xl font-semibold tracking-tight tabular-nums">
                {shown ? formatNumber(value, c, row, c.format !== 'percent') : '–'}
              </dd>
              {before && (
                <dd className="flex flex-wrap items-center gap-x-1.5 text-[13px] text-muted">
                  {t(result.compare === 'year' ? 'delta_year' : 'delta_previous')}
                  <Delta now={value} before={before[c.name]} column={c} className="font-medium" />
                </dd>
              )}
            </div>
          )
        })}
      </dl>
    </div>
  )
}
