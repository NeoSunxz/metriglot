import { Check, ChevronDown, Plus, Search, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { api, type Value } from '../api'
import { t } from '../i18n'
import { fieldLabel } from '../result/format'
import { Button, cx, IconButton, useDismiss, useLoad, useMe } from '../ui'
import { COMPARES, PERIODS, sharedFields, type Choice, type Numbers, type Settings } from './types'

const BOX = 'h-9 rounded-lg border bg-panel px-3 text-sm hover:bg-soft'

export function FilterBar({ settings, numbers, editing, changed, onChange, onReset }: {
  settings: Settings; numbers: Numbers | null; editing: boolean; changed: boolean
  onChange: (s: Settings) => void; onReset: () => void
}) {
  const { model } = useMe()
  const filters = settings.filters ?? []
  const set = (field: string, values: Value[]) =>
    onChange({ ...settings, filters: filters.map((f) => (f.field === field ? { field, values } : f)) })
  const remove = (field: string) => onChange({ ...settings, filters: filters.filter((f) => f.field !== field) })
  const free = sharedFields([], model).filter((f) => model.lookups.includes(f.id.split('.')[0] ?? '') && !filters.some((x) => x.field === f.id))
  const { dates, before } = numbers ?? {}
  return (
    <div className="no-print top-0 z-20 -mx-2 sm:sticky flex flex-wrap items-center gap-2 bg-ground px-2 py-2">
      <select aria-label={t('period')} value={settings.period ?? 'own'} onChange={(e) => onChange({ ...settings, period: e.target.value as Settings['period'] })} className={BOX}>
        {PERIODS.filter((p) => p !== 'own' || !settings.period || settings.period === 'own').map((p) => <option key={p} value={p}>{t(`period_${p}`)}</option>)}
      </select>
      {settings.period === 'custom' && (['start', 'end'] as const).map((side) => (
        <input
          key={side}
          type="date"
          aria-label={t(side === 'start' ? 'from' : 'to')}
          value={settings[side] ?? ''}
          onChange={(e) => onChange({ ...settings, [side]: e.target.value || undefined })}
          className={BOX}
        />
      ))}
      <select aria-label={t('compare')} value={settings.compare ?? 'none'} onChange={(e) => onChange({ ...settings, compare: e.target.value as Settings['compare'] })} className={BOX}>
        {COMPARES.map((c) => <option key={c} value={c}>{t(`compare_${c}`)}</option>)}
      </select>
      {filters.map((f) => (
        <span key={f.field} className="flex items-center">
          <ValuePicker choice={f} onChange={(values) => set(f.field, values)} />
          {editing && <IconButton label={t('remove')} className="size-7" onClick={() => remove(f.field)}><X size={14} /></IconButton>}
        </span>
      ))}
      {editing && free.length > 0 && filters.length < 10 && (
        <label className={cx(BOX, 'flex items-center gap-1 border-dashed text-muted')}>
          <Plus size={14} />
          <select value="" aria-label={t('add_filter')} onChange={(e) => onChange({ ...settings, filters: [...filters, { field: e.target.value }] })} className="bg-transparent">
            <option value="">{t('add_filter')}</option>
            {free.map((f) => <option key={f.id} value={f.id}>{f.table} · {f.label}</option>)}
          </select>
        </label>
      )}
      {changed && !editing && <Button look="quiet" small onClick={onReset}>{t('reset')}</Button>}
      {dates?.start && (
        <span className="ml-auto text-[13px] text-muted">
          {dates.start} – {dates.end ?? t('today')}
          {before && ` · ${t(settings.compare === 'year' ? 'before_year' : 'before_previous')} ${before.start} – ${before.end}`}
        </span>
      )}
    </div>
  )
}

/** A field with the values that have data. */
export function ValuePicker({ choice, onChange }: { choice: Choice; onChange: (values: Value[]) => void }) {
  const { model } = useMe()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useDismiss(open, box, () => setOpen(false))
  const field = model.fields.find((f) => f.id === choice.field)
  const values = choice.values ?? []
  const name = (v: Value) => field?.values?.[String(v)] ?? String(v)
  const label = fieldLabel(choice.field, model)
  return (
    <div ref={box} className="relative">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={cx(BOX, 'flex max-w-64 items-center gap-1.5', values.length > 0 && 'border-accent bg-soft text-accent-strong')}>
        <span className="truncate">
          {label}
          {values.length > 0 && `: ${name(values[0]!)}${values.length > 1 ? ` +${values.length - 1}` : ''}`}
        </span>
        <ChevronDown size={14} className="shrink-0" />
      </button>
      {open && <Values field={choice.field} chosen={values} onChange={onChange} />}
    </div>
  )
}

function Values({ field, chosen, onChange }: { field: string; chosen: Value[]; onChange: (values: Value[]) => void }) {
  const state = useLoad(() => api<{ values: { value: Value; label: string }[] }>('dashboard/values', { field }), field)
  const [filter, setFilter] = useState('')
  const all = state.data?.values ?? []
  const shown = all.filter((v) => v.label.toLowerCase().includes(filter.trim().toLowerCase()))
  const toggle = (v: Value) => onChange(chosen.includes(v) ? chosen.filter((x) => x !== v) : [...chosen, v])
  return (
    <div className="absolute top-full left-0 z-30 mt-1 flex w-60 flex-col rounded-xl border bg-panel p-1 text-sm shadow-lg">
      {all.length > 8 && (
        <div className="flex items-center gap-2 border-b px-2 pb-1">
          <Search size={14} className="text-muted" />
          <input autoFocus type="search" aria-label={t('search')} placeholder={t('search')} value={filter} onChange={(e) => setFilter(e.target.value)} className="h-8 w-full bg-transparent focus:outline-none" />
        </div>
      )}
      <div className="max-h-72 overflow-y-auto">
        {state.error ? <p className="p-3 text-warn">{state.error}</p>
          : !state.data ? <p className="working p-3 text-muted">{t('loading')}</p>
          : !shown.length && <p className="p-3 text-muted">{t('no_match')}</p>}
        {shown.map((v) => (
          <button key={String(v.value)} type="button" role="menuitemcheckbox" aria-checked={chosen.includes(v.value)} onClick={() => toggle(v.value)} className="flex min-h-9 w-full items-center gap-2 rounded-lg px-2 text-left hover:bg-soft">
            <Check size={16} strokeWidth={2.5} className={cx('shrink-0 text-accent', !chosen.includes(v.value) && 'invisible')} />
            <span className="truncate">{v.label}</span>
          </button>
        ))}
      </div>
      {chosen.length > 0 && <Button look="quiet" small className="border-t" onClick={() => onChange([])}>{t('clear')}</Button>}
    </div>
  )
}
