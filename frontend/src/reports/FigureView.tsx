import { Code2, Copy, Download } from 'lucide-react'
import { lazy, Suspense, useMemo, useState } from 'react'
import type { Column } from '../api'
import { moment, t } from '../i18n'
import { DataTable } from '../result/DataTable'
import { saveExcel } from '../result/excel'
import { scopeOf } from '../result/format'
import { Numbers } from '../result/Numbers'
import { PivotTable } from '../result/PivotTable'
import { chartData, isSideways, shapeOf, viewsOf } from '../result/shape'
import { copyText, IconButton, Modal, useMe } from '../ui'
import type { Figure, Stored } from './types'

const Chart = lazy(() => import('../result/Chart'))

export function FigureView({ figure, result, number }: { figure: Figure; result: Stored; number: number }) {
  const [open, setOpen] = useState(false)
  const shape = useMemo(() => shapeOf(result), [result])
  const views = useMemo(() => viewsOf(result), [result])
  const single = result.rows.length === 1 && !shape.time && !shape.dimensions.length && !shape.currency
  const view = figure.view && views.includes(figure.view) ? figure.view : views[0]!
  const measure = shape.measures[0]
  const data = useMemo(
    () => (!single && view !== 'table' && view !== 'pivot' && measure ? chartData(result, measure, shape.currencies[0] ?? null, result.before) : null),
    [single, view, measure, result, shape],
  )
  const narrow = figure.wide === false
  const height = data ? Math.max(narrow ? 260 : 300, isSideways(data, view, narrow) ? data.categories.length * (data.before ? 40 : 30) + 50 : 0) : 0

  return (
    <figure className="print-card group flex min-w-0 flex-col gap-3">
      <figcaption className="flex items-start justify-between gap-2">
        <span className="min-w-0 font-semibold wrap-anywhere">
          <span className="mr-2 font-normal text-muted">{t('figure_n', { n: number })}</span>{figure.title}
        </span>
        {result.sql && <IconButton label={t('how_queried')} className="no-print -my-1" onClick={() => setOpen(true)}><Code2 size={16} /></IconButton>}
      </figcaption>
      {!result.rows.length ? (
        <p className="text-sm text-muted">{t('no_rows')}</p>
      ) : single ? (
        <Numbers result={result} />
      ) : data ? (
        <>
          <Suspense fallback={<div style={{ height }} />}>
            <Chart data={data} view={view} height={height} narrow={narrow} beforeName={t(result.compare === 'year' ? 'before_year' : 'before_previous')} />
          </Suspense>
          {data.hidden > 0 && <p className="text-[13px] text-muted">{t('partly_shown', { n: data.hidden })}</p>}
        </>
      ) : view === 'pivot' ? (
        <PivotTable result={result} measure={measure!} />
      ) : (
        <DataTable result={result} before={result.before} pageSize={20} whole />
      )}
      {figure.note && <p className="text-[13px] text-muted">{figure.note}</p>}
      {open && <HowQueried result={result} title={figure.title} pivoted={view === 'pivot' ? measure : undefined} onClose={() => setOpen(false)} />}
    </figure>
  )
}

function HowQueried({ result, title, pivoted, onClose }: { result: Stored; title: string; pivoted?: Column; onClose: () => void }) {
  const { model } = useMe()
  return (
    <Modal title={t('how_queried')} onClose={onClose}>
      <p className="text-sm">{[scopeOf(result, model), result.at && t('queried_at', { at: moment(result.at) })].filter(Boolean).join(' · ')}</p>
      <pre className="max-h-[50vh] overflow-auto rounded-xl bg-fill p-3 font-mono text-[13px] leading-relaxed">{result.sql}</pre>
      <div className="flex justify-end gap-1">
        <IconButton label={t('copy')} onClick={() => copyText(result.sql)}><Copy size={15} /></IconButton>
        <IconButton label={t('download_excel')} onClick={() => void saveExcel(title, result, pivoted)}><Download size={15} /></IconButton>
      </div>
    </Modal>
  )
}
