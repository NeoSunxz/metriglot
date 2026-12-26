import type { Result, Row } from '../api'
import { t } from '../i18n'
import { Delta } from '../result/Delta'
import { formatNumber, isMeasure } from '../result/format'
import type { Settings } from './types'

export function NumberCard({ result, before, trend, settings }: {
  result: Result; before?: Row[]; trend?: Row[]; settings: Settings
}) {
  const column = result.columns.find(isMeasure)!
  const row = result.rows[0]
  const now = row?.[column.name]
  const earlier = before?.[0]
  const line = (trend ?? []).map((r) => r[column.name]).filter((v) => typeof v === 'number')
  const exact = typeof now === 'number' ? formatNumber(now, column, row) : '–'
  return (
    <>
      <div title={exact} className="text-2xl leading-tight font-semibold tracking-tight whitespace-nowrap">
        {typeof now === 'number' ? formatNumber(now, column, row, column.format !== 'percent') : '–'}
      </div>
      <div className="flex min-h-5 flex-wrap items-center gap-x-1.5 text-[13px] text-muted">
        {earlier && (
          <>
            <span title={typeof earlier[column.name] === 'number' ? formatNumber(earlier[column.name] as number, column, earlier) : undefined}>
              {t(settings.compare === 'year' ? 'delta_year' : 'delta_previous')}
            </span>
            <Delta now={now} before={earlier[column.name]} column={column} className="font-medium" />
          </>
        )}
      </div>
      {line.length > 1 && <Sparkline values={line} />}
    </>
  )
}

function Sparkline({ values }: { values: number[] }) {
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const x = (i: number) => (i / (values.length - 1)) * 100
  const y = (v: number) => 28 - ((v - low) / (high - low || 1)) * 24
  const points = values.map((v, i) => `${x(i).toFixed(2)},${y(v).toFixed(2)}`)
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden className="mt-auto h-8 w-full">
      <polygon points={`0,32 ${points.join(' ')} 100,32`} className="fill-accent opacity-10" />
      <polyline points={points.join(' ')} fill="none" strokeWidth={1.75} strokeLinejoin="round" vectorEffect="non-scaling-stroke" className="stroke-accent" />
    </svg>
  )
}
