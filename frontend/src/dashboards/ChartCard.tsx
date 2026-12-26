import {
  ArrowLeft, ArrowRight, Code2, Copy, CopyPlus, Download, GripVertical, ImageDown, MessageCircleQuestion,
  MoreHorizontal, Pencil, Table2, Trash2, BarChart3,
} from 'lucide-react'
import { lazy, Suspense, useMemo, useRef, useState } from 'react'
import type { Value } from '../api'
import { t } from '../i18n'
import type { ChartHandle } from '../result/Chart'
import { DataTable } from '../result/DataTable'
import { describeScope, download, fieldLabel, toCsv } from '../result/format'
import { PivotTable } from '../result/PivotTable'
import { chartData, shapeOf, viewsOf } from '../result/shape'
import { go } from '../router'
import { Menu, MenuItem } from '../Sidebar'
import { copyText, cx, IconButton, Modal, useMe } from '../ui'
import { NumberCard } from './NumberCard'
import { widthOf, WIDTHS, type CardResult, type Item, type Settings, type Width } from './types'

const Chart = lazy(() => import('../result/Chart'))

// Two columns on phones, six on small and twelve on large screens.
const SPAN: Record<Width, string> = {
  2: '@2xl:col-span-2 @5xl:col-span-2',
  3: '@2xl:col-span-3 @5xl:col-span-3',
  4: '@2xl:col-span-6 @5xl:col-span-4',
  6: '@2xl:col-span-6 @5xl:col-span-6',
  8: '@2xl:col-span-6 @5xl:col-span-8',
  12: '@2xl:col-span-6 @5xl:col-span-12',
}

export interface Edit {
  change: (change: Partial<Item>) => void
  move: (by: number) => void
  open: () => void
  copy: () => void
  remove: () => void
  drag: { onDragStart: () => void; onDragEnter: () => void; onDragEnd: () => void }
}

export function ChartCard({ item, result, settings, edit, onPick }: {
  item: Item; result?: CardResult; settings: Settings; edit?: Edit; onPick: (field: string, value: Value) => void
}) {
  const { model } = useMe()
  const [asTable, setAsTable] = useState(false)
  const [sql, setSql] = useState(false)
  const [grabbed, setGrabbed] = useState(false)
  const chart = useRef<ChartHandle>(null)
  const good = result && !result.error ? result : null

  const shape = useMemo(() => good && shapeOf(good), [good])
  const isNumber = item.view === 'number' && good?.rows.length === 1 && good.request.measures.length === 1 && !good.request.dimensions?.length
  const views = useMemo(() => (good ? viewsOf(good) : []), [good])
  const wanted = item.view && item.view !== 'number' && views.includes(item.view) ? item.view : views[0]
  const view = asTable || !wanted ? 'table' : wanted
  const measure = shape?.measures[0]
  const currency = shape?.currency ? (shape.currencies[0] ?? null) : null
  const data = useMemo(
    () => (good && measure && view !== 'table' && view !== 'pivot' && !isNumber ? chartData(good, measure, currency, good.before) : null),
    [good, measure, view, isNumber, currency],
  )

  // Clicking filters by the field whose names are shown: the bars, or the lines.
  const field = shape?.dimensions.length === 1 ? shape.dimensions[0] : undefined
  const picked = settings.filters?.find((f) => f.picked && f.field === field?.name)?.values
  const pick = (value: Value) => {
    const stored = good?.rows.find((r) => String(r[field!.name] ?? '') === String(value))?.[field!.name]
    if (stored !== undefined && stored !== null) onPick(field!.name, stored)
  }
  const ignored = (result?.ignored ?? []).map((f) => (f === 'time' ? t('period') : fieldLabel(f, model)))
  const own = settings.period === 'own' || !settings.period ? good && describeScope(good.request, model) : describeFixed(item, model)
  const height = item.tall ? 460 : 280

  return (
    <section
      draggable={grabbed}
      onDragStart={edit?.drag.onDragStart}
      onDragEnter={edit?.drag.onDragEnter}
      onDragOver={edit && ((e) => e.preventDefault())}
      onDragEnd={() => (setGrabbed(false), edit?.drag.onDragEnd())}
      className={cx(
        'print-card group flex min-w-0 flex-col gap-2 rounded-2xl border bg-panel p-4',
        item.view === 'number' ? 'col-span-1' : 'col-span-2',
        SPAN[widthOf(item)],
        edit && 'border-dashed border-accent',
      )}
    >
      <div className="flex min-h-6 items-start gap-1">
        {edit && (
          <span title={t('drag')} onMouseDown={() => setGrabbed(true)} onMouseUp={() => setGrabbed(false)} className="mt-0.5 -ml-1 cursor-grab text-muted">
            <GripVertical size={16} />
          </span>
        )}
        <div className="min-w-0 flex-1">
          <h3 className={cx('truncate', isNumber || item.view === 'number' ? 'text-[13px] text-muted' : 'font-semibold')} title={item.title}>{item.title}</h3>
          {own && <p className="truncate text-[13px] text-muted" title={own}>{own}</p>}
          {ignored.length > 0 && <p className="text-xs text-warn">{t('not_filtered', { fields: ignored.join(', ') })}</p>}
        </div>
        <Menu
          label={t('menu')}
          icon={<MoreHorizontal size={16} />}
          className={cx('no-print -mt-1 -mr-2', !edit && 'opacity-0 group-hover:opacity-100 focus-within:opacity-100 has-[[aria-expanded=true]]:opacity-100 max-md:opacity-100')}
        >
          {edit ? (
            <>
              <label className="flex items-center gap-2 px-3 py-1.5 text-[13px]">
                <span className="text-muted">{t('width')}</span>
                <select value={widthOf(item)} onChange={(e) => edit.change({ width: Number(e.target.value) as Width })} className="h-8 flex-1 rounded-lg border bg-panel px-2">
                  {WIDTHS.map((w) => <option key={w} value={w}>{t(`width_${w}`)}</option>)}
                </select>
              </label>
              <MenuItem icon={<Pencil size={15} />} onClick={edit.open}>{t('edit_card')}</MenuItem>
              <MenuItem icon={<ArrowLeft size={15} />} onClick={() => edit.move(-1)}>{t('move_before')}</MenuItem>
              <MenuItem icon={<ArrowRight size={15} />} onClick={() => edit.move(1)}>{t('move_after')}</MenuItem>
              <MenuItem icon={<CopyPlus size={15} />} onClick={edit.copy}>{t('duplicate')}</MenuItem>
              <MenuItem icon={<Trash2 size={15} />} onClick={edit.remove}>{t('remove')}</MenuItem>
            </>
          ) : (
            <>
              <MenuItem icon={<MessageCircleQuestion size={15} />} onClick={() => good && go(`ask/${encodeURIComponent(question(item, good, model))}`)}>{t('ask_why')}</MenuItem>
              {data || asTable ? (
                <MenuItem icon={asTable ? <BarChart3 size={15} /> : <Table2 size={15} />} onClick={() => setAsTable(!asTable)}>{t(asTable ? 'as_chart' : 'as_table')}</MenuItem>
              ) : null}
              {good && <MenuItem icon={<Download size={15} />} onClick={() => download(`${item.title}.csv`, new Blob([toCsv(good)], { type: 'text/csv' }))}>{t('download_csv')}</MenuItem>}
              {data && <MenuItem icon={<ImageDown size={15} />} onClick={() => { const image = chart.current?.image(); if (image) download(`${item.title}.png`, image) }}>{t('download_png')}</MenuItem>}
              {good && <MenuItem icon={<Code2 size={15} />} onClick={() => setSql(true)}>{t('show_sql')}</MenuItem>}
            </>
          )}
        </Menu>
      </div>
      {!result ? (
        <div className="working flex-1 rounded-lg bg-fill" style={{ minHeight: item.view === 'number' ? 72 : height }} />
      ) : result.error ? (
        <p className="text-sm text-warn">{result.error.message}</p>
      ) : !good!.rows.length ? (
        <p className="py-4 text-sm text-muted">{t('no_rows')}</p>
      ) : isNumber ? (
        <NumberCard result={good!} before={good!.before} trend={good!.trend} settings={settings} />
      ) : data ? (
        <>
          <Suspense fallback={<div style={{ height }} />}>
            <Chart ref={chart} data={data} view={view} height={height} picked={picked?.map(String)} onPick={field && !edit ? pick : undefined} beforeName={t(settings.compare === 'year' ? 'before_year' : 'before_previous')} />
          </Suspense>
          {data.hidden > 0 && <p className="text-[13px] text-muted">{t('partly_shown', { n: data.hidden })}</p>}
        </>
      ) : view === 'pivot' ? (
        <PivotTable result={good!} measure={measure!} />
      ) : (
        <DataTable result={good!} before={good!.before} pageSize={item.tall ? 20 : 10} picked={picked} onPick={field && !edit ? pick : undefined} />
      )}
      {sql && good && (
        <Modal title={`${item.title} · SQL`} onClose={() => setSql(false)}>
          <pre className="max-h-[60vh] overflow-auto rounded-xl bg-fill p-3 font-mono text-[13px] leading-relaxed">{good.sql}</pre>
          <div className="flex justify-end"><IconButton label={t('copy')} onClick={() => copyText(good.sql)}><Copy size={15} /></IconButton></div>
        </Modal>
      )}
    </section>
  )
}

type Names = ReturnType<typeof useMe>['model']

/** The conditions that belong to the card itself. Those of the bar are shown there. */
const describeFixed = (item: Item, model: Names) => describeScope({ measures: [], filters: item.request.filters }, model)

const question = (item: Item, result: { request: Item['request'] }, model: Names) =>
  t('ask_card', { title: item.title, scope: describeScope(result.request, model) || '–' })
