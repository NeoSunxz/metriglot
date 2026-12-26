import { AreaChart, BarChart3, ChartPie, Grid3x3, Hash, LineChart, Plus, Table2, X } from 'lucide-react'
import { useState } from 'react'
import type { Column, QueryRequest, View } from '../api'
import { t } from '../i18n'
import { describeQuery } from '../result/format'
import { Button, cx, Field, IconButton, Input, Modal, Select, useMe } from '../ui'
import { ValuePicker } from './FilterBar'
import { COMPARES, sharedFields, WIDTHS, widthOf, type Item, type Settings, type Width } from './types'

const VIEWS = [
  ['number', Hash], ['line', LineChart], ['area', AreaChart], ['bar', BarChart3], ['pie', ChartPie], ['table', Table2], ['pivot', Grid3x3],
] as const
// How many measures and groups each kind can show.
const MEASURES: Record<View, number> = { number: 1, pie: 1, bar: 4, line: 4, area: 4, table: 8, pivot: 1 }
const GROUPS: Record<View, number> = { number: 0, pie: 1, bar: 1, line: 1, area: 1, table: 3, pivot: 2 }
const TOPS = [5, 8, 10, 15, 20, 30]
const GRAINS = ['day', 'week', 'month', 'quarter', 'year'] as const

/** In a report every figure has its own dates. On a dashboard the bar above the cards sets them. */
export type Dates = Pick<Settings, 'start' | 'end' | 'compare'>

export function CardEditor({ item, title: heading, dates, onDone, onClose }: {
  item: Item | null; title?: string; dates?: Dates; onDone: (item: Item, dates: Dates) => void; onClose: () => void
}) {
  const { model } = useMe()
  const old = item?.request
  const [view, setView] = useState<View>(item?.view ?? 'bar')
  const [measures, setMeasures] = useState(old?.measures ?? [model.measures[0]!.id])
  const [groups, setGroups] = useState(old?.dimensions ?? [])
  const [filters, setFilters] = useState(old?.filters ?? [])
  const [limit, setLimit] = useState(old?.limit && old.limit <= 100 ? old.limit : 10)
  const [rising, setRising] = useState(old?.order_by?.[0]?.desc === false)
  const [title, setTitle] = useState(item?.title ?? '')
  const [width, setWidth] = useState<Width | null>(item ? widthOf(item) : null)
  const [tall, setTall] = useState(!!item?.tall)
  const [own, setOwn] = useState<Dates>(dates ?? {})
  const [grain, setGrain] = useState<Column['grain']>(old?.time?.grain ?? 'month')
  const most = dates && view === 'number' ? 8 : MEASURES[view]

  const listed = view === 'table' || view === 'pivot'
  const dated = view === 'line' || view === 'area' || (view === 'pivot' && !!old?.time?.grain) || (view === 'table' && !!old?.time?.grain && !groups.length)
  const used = measures.slice(0, most)
  const fields = sharedFields(used, model)
  const by = groups.filter((g) => fields.some((f) => f.id === g)).slice(0, used.length > 1 && dated ? 0 : dated ? 1 : GROUPS[view])
  const ranked = by.length > 0 && !dated
  const chosen = filters.filter((f) => f.values.length || f.op)
  const request: QueryRequest = {
    measures: used,
    ...(by.length ? { dimensions: by } : {}),
    ...(chosen.length ? { filters: chosen } : {}),
    // On a dashboard the bar above the cards decides the dates and how fine the steps are.
    ...(dates ? { time: { start: own.start || undefined, end: own.end || undefined, grain: dated ? grain : undefined } } : old?.time || dated ? { time: { ...old?.time, grain: dated ? (old?.time?.grain ?? 'month') : undefined } } : {}),
    ...(ranked ? { order_by: [{ field: used[0]!, desc: !rising }], ...(listed ? {} : { limit }) } : {}),
  }
  const comparable = !!own.start && by.length + Number(dated) <= 1
  const ready = view === 'pivot' ? by.length + Number(dated) > 1 : view === 'number' || view === 'table' || dated || by.length > 0
  const name = describeQuery({ ...request, time: undefined }, model)
  const measure = (id: string) => model.measures.find((m) => m.id === id)
  const kinds = new Set(used.map((id) => measure(id)?.format))

  return (
    <Modal title={heading ?? t(item ? 'edit_card' : 'add_card')} onClose={onClose}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          onDone({ title: title.trim() || name, view, request, width: width ?? undefined, tall: tall || undefined }, { ...own, compare: comparable ? own.compare : 'none' })
        }}
      >
        <div role="group" aria-label={t('card_kind')} className="grid grid-cols-7 gap-1 rounded-xl bg-fill p-1">
          {VIEWS.map(([v, Icon]) => (
            <button key={v} type="button" aria-pressed={v === view} onClick={() => setView(v)} className={cx('flex flex-col items-center gap-1 rounded-lg py-2 text-xs', v === view ? 'bg-panel font-medium text-accent shadow-sm' : 'text-muted hover:text-ink')}>
              <Icon size={18} />{t(`kind_${v}`)}
            </button>
          ))}
        </div>
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend className="mb-1.5 font-medium">{t('measure')}</legend>
          {used.map((id, i) => (
            <div key={id} className="flex items-center gap-1">
              <Select aria-label={t('measure')} value={id} onChange={(e) => setMeasures(used.map((m, n) => (n === i ? e.target.value : m)))}>
                {model.measures.filter((m) => m.id === id || !used.includes(m.id)).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
              </Select>
              {used.length > 1 && <IconButton label={t('remove')} onClick={() => setMeasures(used.filter((m) => m !== id))}><X size={16} /></IconButton>}
            </div>
          ))}
          {used.length < most && (
            <Button small look="quiet" className="self-start" onClick={() => setMeasures([...used, model.measures.find((m) => !used.includes(m.id) && m.format === measure(used[0]!)?.format)?.id ?? model.measures.find((m) => !used.includes(m.id))!.id])}>
              <Plus size={14} />{t('add_measure')}
            </Button>
          )}
          {!listed && view !== 'number' && kinds.size > 1 && <p className="text-[13px] text-warn">{t('different_units')}</p>}
        </fieldset>
        {GROUPS[view] > 0 && !(dated && used.length > 1) && (
          <fieldset className="flex flex-col gap-2 text-sm">
            <legend className="mb-1.5 font-medium">{t(dated ? 'lines_by' : 'group_by')}</legend>
            {[...by, ...(by.length < (dated ? 1 : GROUPS[view]) ? [''] : [])].map((id, i) => (
              <Select key={i} aria-label={t('group_by')} required={!dated && view !== 'table'} value={id} onChange={(e) => setGroups([...by.slice(0, i), e.target.value, ...by.slice(i + 1)].filter(Boolean))}>
                <option value="">{t(dated || view === 'table' ? 'no_groups' : 'choose')}</option>
                {fields.filter((f) => f.id === id || !by.includes(f.id)).map((f) => <option key={f.id} value={f.id}>{f.table} · {f.label}</option>)}
              </Select>
            ))}
          </fieldset>
        )}
        {ranked && (
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('order')}>
              <Select value={rising ? 'up' : 'down'} onChange={(e) => setRising(e.target.value === 'up')}>
                <option value="down">{t('highest_first')}</option>
                <option value="up">{t('lowest_first')}</option>
              </Select>
            </Field>
            {!listed && (
              <Field label={t('how_many')}>
                <Select value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
                  {[...new Set([...TOPS, limit])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n}</option>)}
                </Select>
              </Field>
            )}
          </div>
        )}
        <fieldset className="flex flex-wrap items-center gap-2 text-sm">
          <legend className="mb-1.5 font-medium">{t('only_with')}</legend>
          {filters.map((f, i) => (
            <span key={f.field} className="flex items-center">
              {!f.op || f.op === 'in' ? <ValuePicker choice={f} onChange={(values) => setFilters(filters.map((x, n) => (n === i ? { ...x, values } : x)))} /> : <span>{f.field} {f.op}</span>}
              <IconButton label={t('remove')} className="size-7" onClick={() => setFilters(filters.filter((_, n) => n !== i))}><X size={14} /></IconButton>
            </span>
          ))}
          <select value="" aria-label={t('add_filter')} onChange={(e) => setFilters([...filters, { field: e.target.value, values: [] }])} className="h-9 rounded-lg border border-dashed bg-panel px-3 text-muted">
            <option value="">+ {t('add_filter')}</option>
            {fields.filter((f) => !filters.some((x) => x.field === f.id)).map((f) => <option key={f.id} value={f.id}>{f.table} · {f.label}</option>)}
          </select>
        </fieldset>
        <Field label={t('card_title')}><Input maxLength={200} value={title} placeholder={name} onChange={(e) => setTitle(e.target.value)} /></Field>
        {dates ? (
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('from')}><Input type="date" value={own.start ?? ''} max={own.end} onChange={(e) => setOwn({ ...own, start: e.target.value })} /></Field>
            <Field label={t('to')}><Input type="date" value={own.end ?? ''} min={own.start} onChange={(e) => setOwn({ ...own, end: e.target.value })} /></Field>
            {comparable && (
              <Field label={t('compare')}>
                <Select value={own.compare ?? 'none'} onChange={(e) => setOwn({ ...own, compare: e.target.value as Dates['compare'] })}>
                  {COMPARES.map((c) => <option key={c} value={c}>{t(`compare_${c}`)}</option>)}
                </Select>
              </Field>
            )}
            {dated && (
              <Field label={t('steps')}>
                <Select value={grain} onChange={(e) => setGrain(e.target.value as Column['grain'])}>
                  {GRAINS.map((g) => <option key={g} value={g}>{t(`grain_${g}`)}</option>)}
                </Select>
              </Field>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-3">
            <Field label={t('width')}>
              <Select value={width ?? (view === 'number' ? 2 : 6)} onChange={(e) => setWidth(Number(e.target.value) as Width)}>
                {WIDTHS.map((w) => <option key={w} value={w}>{t(`width_${w}`)}</option>)}
              </Select>
            </Field>
            {view !== 'number' && (
              <Field label={t('height')}>
                <Select value={tall ? 'tall' : 'normal'} onChange={(e) => setTall(e.target.value === 'tall')}>
                  <option value="normal">{t('height_normal')}</option>
                  <option value="tall">{t('height_tall')}</option>
                </Select>
              </Field>
            )}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('cancel')}</Button>
          <Button look="primary" type="submit" disabled={!ready}>{t('done')}</Button>
        </div>
      </form>
    </Modal>
  )
}
