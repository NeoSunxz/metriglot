import {
  AreaChart, BarChart3, ChartPie, Code2, Copy, Download, FileSpreadsheet, FileText, Grid3x3, Hash, ImageDown, LayoutDashboard, LineChart, Table2,
} from 'lucide-react'
import { lazy, Suspense, useMemo, useRef, useState } from 'react'
import type { Result, View } from '../api'
import { t } from '../i18n'
import { copyText, cx, IconButton, useMe } from '../ui'
import type { ChartHandle } from './Chart'
import { DataTable } from './DataTable'
import { Numbers } from './Numbers'
import { PivotTable } from './PivotTable'
import { SaveToDashboard } from '../dashboards/SaveToDashboard'
import { Menu, MenuItem } from '../Menu'
import { saveExcel } from './excel'
import { columnLabel, download, isMeasure, nameOf, scopeOf, toCsv } from './format'
import { chartData, isSideways, shapeOf, viewsOf } from './shape'

const Chart = lazy(() => import('./Chart'))
const ICONS = { number: Hash, table: Table2, pivot: Grid3x3, bar: BarChart3, line: LineChart, area: AreaChart, pie: ChartPie }

export function ResultCard({ result, title, view: wanted, saveable = true }: {
  result: Result; title?: string; view?: View | null; saveable?: boolean
}) {
  const { model } = useMe()
  const views = useMemo(() => viewsOf(result), [result])
  const shape = useMemo(() => shapeOf(result), [result])
  const [chosen, setChosen] = useState<View | null>(wanted ?? null)
  const [measureName, setMeasure] = useState<string | null>(null)
  const [currencyName, setCurrency] = useState<string | null>(null)
  const [sql, setSql] = useState(false)
  const [saving, setSaving] = useState(false)
  const chart = useRef<ChartHandle>(null)

  const view = chosen && views.includes(chosen) ? chosen : views[0]!
  const measure = shape.measures.find((m) => m.name === measureName) ?? shape.measures[0]
  const byCurrency = shape.currency && measure?.currency_field === shape.currency.name
  const currency = byCurrency || shape.currencies.length > 1
    ? currencyName && shape.currencies.includes(currencyName) ? currencyName : shape.currencies[0]!
    : null
  const data = useMemo(
    () => (view !== 'table' && view !== 'pivot' && measure ? chartData(result, measure, currency, result.before) : null),
    [result, measure, currency, view],
  )
  const heading = title ?? nameOf(result, model)
  const scope = scopeOf(result, model)
  // Measures of one kind share a chart, so only different kinds need a choice.
  const kinds = shape.measures.filter(
    (m, i, all) => shape.dimensions.length + (shape.time ? 1 : 0) > 1 || all.findIndex((x) => x.format === m.format) === i,
  )
  const single = result.rows.length === 1 && result.columns.every(isMeasure)

  return (
    <section className="print-card flex min-w-0 flex-col gap-3 rounded-2xl border bg-panel p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-56">
          <h3 className="font-semibold">{heading}</h3>
          {scope && <p className="text-[13px] text-muted">{scope}</p>}
        </div>
        <div className="no-print flex flex-wrap items-center gap-0.5">
          {views.length > 1 && (
            <div className="mr-2 flex rounded-lg bg-fill p-0.5">
              {views.map((v) => {
                const Icon = ICONS[v]
                return (
                  <button
                    key={v}
                    type="button"
                    title={t(`view_${v}`)}
                    aria-label={t(`view_${v}`)}
                    aria-pressed={v === view}
                    onClick={() => setChosen(v)}
                    className={cx('flex h-7 w-8 items-center justify-center rounded-md', v === view ? 'bg-panel text-accent shadow-sm' : 'text-muted hover:text-ink')}
                  >
                    <Icon size={16} />
                  </button>
                )
              })}
            </div>
          )}
          {saveable && !result.title && result.rows.length > 0 && (
            <IconButton label={t('add_to_dashboard')} onClick={() => setSaving(true)}><LayoutDashboard size={17} /></IconButton>
          )}
          {result.rows.length > 0 && (
            <Menu label={t('download')} icon={<Download size={17} />}>
              <MenuItem icon={<FileSpreadsheet size={15} />} onClick={() => void saveExcel(heading, result, view === 'pivot' ? measure : undefined)}>{t('download_excel')}</MenuItem>
              <MenuItem icon={<FileText size={15} />} onClick={() => download(`${heading}.csv`, new Blob([toCsv(result)], { type: 'text/csv' }))}>{t('download_csv')}</MenuItem>
              {data && (
                <MenuItem
                  icon={<ImageDown size={15} />}
                  onClick={() => {
                    const image = chart.current?.image()
                    if (image) download(`${heading}.png`, image)
                  }}
                >
                  {t('download_png')}
                </MenuItem>
              )}
            </Menu>
          )}
          <IconButton label={t('show_sql')} aria-pressed={sql} onClick={() => setSql(!sql)}><Code2 size={17} /></IconButton>
        </div>
      </div>

      {(data || view === 'pivot') && (kinds.length > 1 || (currency !== null && shape.currencies.length > 1)) && (
        <div className="no-print flex flex-wrap gap-3 text-[13px]">
          {kinds.length > 1 && (
            <Choice label={t('measure')} value={measure!.name} onChange={setMeasure} options={kinds.map((m) => [m.name, columnLabel(m)])} />
          )}
          {data && currency !== null && shape.currencies.length > 1 && (
            <Choice label={t('currency')} value={currency} onChange={setCurrency} options={shape.currencies.map((c) => [c, c || '–'])} />
          )}
        </div>
      )}

      {result.rows.length === 0 ? (
        <p className="py-4 text-sm text-muted">{t('no_rows')}</p>
      ) : single ? (
        <Numbers result={result} />
      ) : data ? (
        <>
          <Suspense fallback={<div style={{ height: 320 }} />}>
            <Chart
              ref={chart}
              data={data}
              view={view}
              beforeName={t(result.compare === 'year' ? 'before_year' : 'before_previous')}
              height={Math.max(280, isSideways(data, view) ? data.categories.length * 26 + 40 : 0)}
            />
          </Suspense>
          {data.hidden > 0 && <p className="text-[13px] text-muted">{t('partly_shown', { n: data.hidden })}</p>}
        </>
      ) : view === 'pivot' ? (
        <PivotTable result={result} measure={measure!} />
      ) : (
        <DataTable result={result} before={result.before} />
      )}

      {sql && (
        <div className="flex items-start gap-1 rounded-xl bg-fill p-2">
          <pre className="max-h-80 min-w-0 flex-1 overflow-auto p-2 font-mono text-[13px] leading-relaxed">{result.sql}</pre>
          <IconButton label={t('copy')} onClick={() => copyText(result.sql)}><Copy size={15} /></IconButton>
        </div>
      )}
      {saving && <SaveToDashboard title={heading} view={view} request={result.request} onClose={() => setSaving(false)} />}
    </section>
  )
}

function Choice({ label, value, options, onChange }: {
  label: string; value: string; options: string[][]; onChange: (v: string) => void
}) {
  return (
    <label className="flex items-center gap-2 text-muted">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-8 rounded-lg border bg-panel px-2 text-ink">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  )
}
