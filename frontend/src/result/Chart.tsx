import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsType } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { useEffect, useImperativeHandle, useRef, type Ref } from 'react'
import type { View } from '../api'
import { t } from '../i18n'
import { useTheme } from '../theme'
import { isSideways, slots, type ChartData } from './shape'

use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

// Chosen so that neighbours stay apart for people who see colours differently.
const LIGHT = ['#0a8f63', '#3b7de0', '#e8702a', '#7a55d6', '#b98a00', '#d9478a', '#1aa5b8', '#c8393b']
const DARK = ['#1fae7c', '#338ced', '#e76624', '#9887ef', '#d28e05', '#e24d8b', '#0aa5b5', '#eb6263']

export interface ChartHandle {
  image: () => string | undefined
}

interface Props {
  data: ChartData
  view: View
  height?: number
  upright?: boolean
  /** Half as wide as usual, so names need the space beside the bars earlier. */
  narrow?: boolean
  /** Stored values that were clicked. The others step back. */
  picked?: string[]
  onPick?: (key: string) => void
  /** What the earlier period is called. */
  beforeName?: string
  ref?: Ref<ChartHandle>
}

export default function Chart({ data, view, height = 320, upright = false, narrow = false, picked, onPick, beforeName, ref }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const latest = useRef({ data, view, narrow, onPick })
  latest.current = { data, view, narrow, onPick }
  const { dark, printing } = useTheme()

  useImperativeHandle(ref, () => ({
    image: () =>
      chart.current?.getDataURL({ pixelRatio: 2, backgroundColor: dark ? '#172320' : '#ffffff' }),
  }))

  useEffect(() => {
    const instance = init(box.current!)
    chart.current = instance
    const observer = new ResizeObserver(() => instance.resize())
    observer.observe(box.current!)
    instance.on('click', (e) => {
      const { data, view, onPick } = latest.current
      const bySeries = view !== 'pie' && data.series.some((s) => s.key)
      const key = bySeries ? data.series[e.seriesIndex ?? 0]?.key : data.dated ? '' : data.keys[e.dataIndex]
      if (key) onPick?.(key)
    })
    // Short bars are hard to hit, so the whole row or column of a bar counts.
    instance.getZr().on('click', (e) => {
      const { data, view, narrow, onPick } = latest.current
      if (e.target || view !== 'bar' || data.dated || !onPick) return
      const at = [e.offsetX, e.offsetY]
      if (!instance.containPixel('grid', at)) return
      const [x, y] = instance.convertFromPixel('grid', at) as number[]
      const key = data.keys[Math.round(isSideways(data, view, narrow) ? y! : x!)]
      if (key) onPick(key)
    })
    return () => {
      observer.disconnect()
      instance.dispose()
    }
  }, [])

  const chosen = picked?.join('\u0000')
  useEffect(() => {
    const shown = options(data, view, dark, upright, narrow, picked, beforeName, !!onPick)
    chart.current?.setOption(printing ? { ...shown, animation: false } : shown, true)
    // The browser prints right away, so the chart cannot wait for the next frame.
    if (printing) chart.current?.getZr().flush()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, view, dark, printing, upright, narrow, chosen, beforeName, !!onPick])

  const names = data.series.map((s) => s.name).join(', ')
  return <div ref={box} role="img" aria-label={names} style={{ height }} className="w-full" />
}

function options(
  data: ChartData, view: View, dark: boolean, upright: boolean, narrow: boolean, picked: string[] | undefined,
  beforeName = t('before_previous'), clickable = false,
) {
  const ink = dark ? '#e6efeb' : '#14302a'
  const muted = dark ? '#9bb0a8' : '#5a6f68'
  const line = dark ? '#2a3a35' : '#dbe4df'
  const quiet = dark ? '#4a5d56' : '#c3cfc9'
  const panel = dark ? '#172320' : '#ffffff'
  const colours = dark ? DARK : LIGHT
  const cursor = clickable ? 'pointer' : 'default'
  const faded = (key: string) => (picked?.length && !picked.includes(key) ? 0.25 : 1)
  const base = {
    color: colours,
    textStyle: { fontFamily: 'inherit' },
    animationDuration: 300,
    tooltip: {
      // Drawn on the canvas: the security policy of the page forbids styles inside HTML.
      renderMode: 'richText' as const,
      confine: true,
      backgroundColor: panel,
      borderColor: line,
      textStyle: { color: ink, fontSize: 13 },
      valueFormatter: (v: unknown) => (typeof v === 'number' ? data.format(v) : '–'),
    },
  }
  const legend = { type: 'scroll' as const, top: 0, left: 0, textStyle: { color: muted }, icon: 'circle', itemHeight: 9, itemWidth: 9, itemGap: 16 }

  if (view === 'pie') {
    const values = data.series[0]?.values ?? []
    const total = values.reduce<number>((sum, v) => sum + (v ?? 0), 0)
    const share = (name: string) => (((values[data.categories.indexOf(name)] ?? 0) / (total || 1)) * 100).toFixed(1)
    const colour = slots('pie', data.categories)
    return {
      ...base,
      // Shares are part of the legend: labels around the ring are cut off on phones.
      legend: { ...legend, type: 'plain' as const, top: 'auto', bottom: 0, left: 'center', formatter: (name: string) => `${name} ${share(name)}%` },
      tooltip: { ...base.tooltip, trigger: 'item' as const },
      series: [{
        type: 'pie' as const,
        cursor,
        radius: ['46%', '74%'],
        center: ['50%', '39%'],
        itemStyle: { borderColor: panel, borderWidth: 2 },
        label: { show: false },
        data: data.categories.map((name, i) => ({
          name,
          value: values[i] ?? 0,
          itemStyle: { color: colours[colour[i]! % colours.length], opacity: faded(data.keys[i]!) },
        })),
      }],
    }
  }

  const sideways = !upright && isSideways(data, view, narrow)
  const many = data.series.length > 1 || !!data.before
  const labelled = sideways && !data.before && data.categories.length <= 12
  const names = {
    type: 'category' as const,
    data: data.categories,
    inverse: sideways,
    boundaryGap: view === 'bar',
    axisLine: { lineStyle: { color: line } },
    axisTick: { show: false },
    axisLabel: { color: muted, hideOverlap: true, ...(sideways ? { width: 150, overflow: 'truncate' as const } : {}) },
  }
  const values = {
    type: 'value' as const,
    // A rate moves within a narrow band that a line from zero would flatten. Some room below
    // keeps small movements small.
    min: view === 'line' && data.rate
      ? (v: { min: number; max: number }) => {
          const step = v.max > 0.3 ? 0.05 : 0.01
          return Math.max(0, Math.floor((v.min - v.max * 0.2) / step) * step)
        }
      : undefined,
    axisLabel: { color: muted, hideOverlap: true, formatter: (v: number) => data.format(v, true) },
    splitLine: { lineStyle: { color: line } },
  }
  const mark = view === 'bar'
    ? { type: 'bar' as const, cursor, barMaxWidth: 24, barGap: '10%' }
    : { type: 'line' as const, cursor, symbolSize: 6, showSymbol: data.categories.length <= 40 }
  const earlier = data.before && {
    ...mark,
    name: beforeName,
    data: view === 'bar' ? data.before.map((value, i) => ({ value, itemStyle: { opacity: faded(data.keys[i]!) } })) : data.before,
    showSymbol: false,
    color: quiet,
    lineStyle: { width: 2, color: quiet },
    itemStyle: { color: quiet, borderRadius: sideways ? [0, 4, 4, 0] : [4, 4, 0, 0] },
  }
  const series = data.series.map((s) => {
    const color = colours[s.slot % colours.length]
    return {
      ...mark,
      name: s.name,
      color,
      data: view === 'bar' && !s.key
        ? s.values.map((value, i) => ({ value, itemStyle: { opacity: faded(data.keys[i]!) } }))
        : s.values,
      ...(view === 'bar'
        ? {
            itemStyle: { borderRadius: sideways ? [0, 4, 4, 0] : [4, 4, 0, 0], opacity: s.key ? faded(s.key) : 1 },
            label: { show: labelled, position: 'right' as const, color: muted, formatter: (p: { value: unknown }) => (typeof p.value === 'number' ? data.format(p.value, true) : '') },
          }
        : {
            lineStyle: { width: 2.5, opacity: faded(s.key) },
            itemStyle: { opacity: faded(s.key) },
            areaStyle: view === 'area' ? { opacity: 0.16 * faded(s.key) } : undefined,
          }),
    }
  })
  return {
    ...base,
    legend: many ? legend : undefined,
    grid: { left: 4, right: labelled ? 64 : 20, top: many ? 40 : 14, bottom: 4, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
    tooltip: { ...base.tooltip, trigger: 'axis' as const, axisPointer: { type: view === 'bar' ? ('shadow' as const) : ('line' as const) } },
    xAxis: sideways ? values : names,
    yAxis: sideways ? names : values,
    series: earlier ? [...series, { ...earlier, z: 1 }] : series,
  }
}
