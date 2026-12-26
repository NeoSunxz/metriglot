import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsType } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { useEffect, useImperativeHandle, useRef, type Ref } from 'react'
import type { View } from '../api'
import { useTheme } from '../theme'
import type { ChartData } from './shape'

use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const LIGHT = ['#0b6b50', '#d97b29', '#3a6ea5', '#b5485d', '#7a6bb0', '#5f8f3a', '#c2a02e', '#5a6f68']
const DARK = ['#3fb68f', '#eda05a', '#76a9dd', '#e0849a', '#aa9ce0', '#9bca74', '#e0c45c', '#9bb0a8']

export interface ChartHandle {
  image: () => string | undefined
}

export default function Chart({ data, view, height = 320, upright = false, ref }: {
  data: ChartData; view: View; height?: number; upright?: boolean; ref?: Ref<ChartHandle>
}) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const dark = useTheme().dark

  useImperativeHandle(ref, () => ({
    image: () =>
      chart.current?.getDataURL({ pixelRatio: 2, backgroundColor: dark ? '#172320' : '#ffffff' }),
  }))

  useEffect(() => {
    const instance = init(box.current!)
    chart.current = instance
    const observer = new ResizeObserver(() => instance.resize())
    observer.observe(box.current!)
    return () => {
      observer.disconnect()
      instance.dispose()
    }
  }, [])

  useEffect(() => {
    chart.current?.setOption(options(data, view, dark, upright), true)
  }, [data, view, dark, upright])

  const names = data.series.map((s) => s.name).join(', ')
  return <div ref={box} role="img" aria-label={names} style={{ height }} className="w-full" />
}

function options(data: ChartData, view: View, dark: boolean, upright: boolean) {
  const ink = dark ? '#e6efeb' : '#14302a'
  const muted = dark ? '#9bb0a8' : '#5a6f68'
  const line = dark ? '#2a3a35' : '#dbe4df'
  const panel = dark ? '#172320' : '#ffffff'
  const base = {
    color: dark ? DARK : LIGHT,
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
  const legend = { type: 'scroll' as const, top: 0, left: 0, textStyle: { color: muted }, icon: 'circle', itemHeight: 9 }

  if (view === 'pie') {
    const values = data.series[0]?.values ?? []
    const total = values.reduce<number>((sum, v) => sum + (v ?? 0), 0)
    const share = (name: string) => (((values[data.categories.indexOf(name)] ?? 0) / (total || 1)) * 100).toFixed(1)
    return {
      ...base,
      // Shares are part of the legend: labels around the ring are cut off on phones.
      legend: { ...legend, type: 'plain' as const, top: 'auto', bottom: 0, left: 'center', formatter: (name: string) => `${name} ${share(name)}%` },
      tooltip: { ...base.tooltip, trigger: 'item' as const },
      series: [{
        type: 'pie' as const,
        radius: ['46%', '74%'],
        center: ['50%', '39%'],
        itemStyle: { borderColor: panel, borderWidth: 2 },
        label: { show: false },
        data: data.categories.map((name, i) => ({ name, value: values[i] ?? 0 })),
      }],
    }
  }

  const many = data.series.length > 1
  // Long names are easier to read next to horizontal bars.
  const sideways =
    view === 'bar' && !upright && !data.dated && !many && (data.categories.length > 8 || data.categories.some((c) => c.length > 10))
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
    axisLabel: { color: muted, hideOverlap: true, formatter: (v: number) => data.format(v, true) },
    splitLine: { lineStyle: { color: line } },
  }
  return {
    ...base,
    legend: many ? legend : undefined,
    grid: { left: 4, right: 20, top: many ? 40 : 14, bottom: 4, outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const },
    tooltip: { ...base.tooltip, trigger: 'axis' as const, axisPointer: { type: view === 'bar' ? ('shadow' as const) : ('line' as const) } },
    xAxis: sideways ? values : names,
    yAxis: sideways ? names : values,
    series: data.series.map((s) => ({
      name: s.name,
      data: s.values,
      ...(view === 'bar'
        ? { type: 'bar' as const, barMaxWidth: 36, itemStyle: { borderRadius: sideways ? [0, 4, 4, 0] : [4, 4, 0, 0] } }
        : {
            type: 'line' as const,
            symbolSize: 6,
            showSymbol: s.values.length <= 40,
            lineStyle: { width: 2.5 },
            areaStyle: view === 'area' ? { opacity: 0.16 } : undefined,
          }),
    })),
  }
}
