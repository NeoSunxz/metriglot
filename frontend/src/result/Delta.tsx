import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react'
import type { Column, Value } from '../api'
import { language, t } from '../i18n'
import { cx } from '../ui'

/** The change since the earlier period. Rates change by points, not by percent of a percent. */
export function Delta({ now, before, column, className }: {
  now?: Value; before?: Value; column: Column; className?: string
}) {
  if (typeof now !== 'number' || typeof before !== 'number') return null
  const rate = column.format === 'percent'
  if (!rate && !before) return null
  const change = rate ? (now - before) * 100 : (now - before) / Math.abs(before)
  const shown = Math.round(change * (rate ? 10 : 1000))
  const text = rate
    ? t('points', { n: new Intl.NumberFormat(language(), { maximumFractionDigits: 1 }).format(Math.abs(change)) })
    : new Intl.NumberFormat(language(), { style: 'percent', maximumFractionDigits: 1 }).format(Math.abs(change))
  const Arrow = shown > 0 ? ArrowUpRight : shown < 0 ? ArrowDownRight : Minus
  const good = shown && column.better ? (shown > 0) === (column.better === 'higher') : null
  return (
    <span
      title={t(good === null ? 'change' : good ? 'change_good' : 'change_bad')}
      className={cx('inline-flex items-center gap-0.5 whitespace-nowrap', good === null ? 'text-muted' : good ? 'text-accent' : 'text-warn', className)}
    >
      <Arrow size={14} aria-label={t(shown > 0 ? 'up' : shown < 0 ? 'down' : 'unchanged')} />
      {text}
    </span>
  )
}
