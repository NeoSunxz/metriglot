import type PptxGenJS from 'pptxgenjs'
import type { Column, Result, View } from '../api'
import { language, moment, t } from '../i18n'
import { LIGHT } from '../result/colours'
import { columnLabel, download, formatCell, formatNumber, isMeasure } from '../result/format'
import { chartData, isSideways, pivotOf, shapeOf, viewsOf } from '../result/shape'
import { personName } from '../ui'
import { describeDates } from './dates'
import type { Content, Figure, Report } from './types'

type Slide = PptxGenJS.Slide
type Words = PptxGenJS.TextProps[]
interface Box { x: number; y: number; w: number; h: number }

const [INK, MUTED, LINE, ACCENT, SOFT] = ['17191F', '5B6270', 'E3E6EB', '1D4ED8', 'E9EFFC']
const COLOURS = LIGHT.map((c) => c.slice(1).toUpperCase())
const WIDE = 13.33 // inches
const LEFT = 0.7
const FULL = WIDE - 2 * LEFT
const ROWS = 11 // of a table that still can be read from the back of a room

/** A report as slides. Charts and tables stay editable. */
export async function savePptx(report: Pick<Report, keyof Content | 'author' | 'created_at' | 'results'>) {
  const { default: Pptx } = await import('pptxgenjs')
  const deck = new Pptx()
  deck.layout = 'LAYOUT_WIDE'
  deck.title = report.title
  const font = language().startsWith('zh') ? 'Microsoft YaHei' : 'Segoe UI'
  deck.theme = { headFontFace: font, bodyFontFace: font }
  deck.defineSlideMaster({
    title: 'PAGE',
    background: { color: 'FFFFFF' },
    objects: [{ text: { text: report.title, options: { x: LEFT, y: 7.02, w: 10, h: 0.3, margin: 0, fontSize: 10, color: MUTED } } }],
    slideNumber: { x: WIDE - LEFT - 0.6, y: 7.02, w: 0.6, h: 0.3, margin: 0, fontSize: 10, color: MUTED, align: 'right' },
  })

  const cover = deck.addSlide()
  cover.background = { color: ACCENT }
  cover.addText(report.title, { x: LEFT, y: 2.2, w: 11, h: 2, margin: 0, fontSize: report.title.length > 40 ? 32 : 40, bold: true, color: 'FFFFFF', valign: 'bottom' })
  const about = [describeDates(report.start, report.end), personName(report.author), moment(report.created_at)].filter(Boolean)
  cover.addText(about.join('  ·  '), { x: LEFT, y: 4.45, w: 11, h: 0.5, margin: 0, fontSize: 16, color: 'DCE6FF' })

  const page = (title: string): Slide => {
    const slide = deck.addSlide({ masterName: 'PAGE' })
    slide.addText(title, { x: LEFT, y: 0.45, w: FULL, h: 0.9, margin: 0, fontSize: title.length > 44 ? 20 : 26, bold: true, color: INK, valign: 'middle' })
    return slide
  }
  const text = (slide: Slide, content: Words, box: Box) =>
    slide.addText(content, { ...box, margin: 0, valign: 'top', color: INK, paraSpaceAfter: 8, lineSpacingMultiple: 1.2, fontSize: size(content, box) })

  if (report.summary) text(page(t('summary')), words(report.summary), { x: LEFT, y: 1.6, w: FULL, h: 5.1 })

  let number = 0
  for (const section of report.sections) {
    const figures = section.figures.map((figure) => ({ figure, number: ++number }))
    const written = words(section.text)
    const first = page(section.title)
    if (!figures.length) {
      text(first, written, { x: LEFT, y: 1.6, w: FULL, h: 5.1 })
      continue
    }
    // The first figure stands beside the text. The others follow in pairs.
    const beside = figures.shift()!
    const left = section.text ? 4.1 : 0
    if (left) text(first, written, { x: LEFT, y: 1.6, w: left, h: 5.1 })
    draw(first, beside, { x: LEFT + (left && left + 0.4), y: 1.6, w: FULL - (left && left + 0.4), h: 5.1 })
    while (figures.length) {
      const slide = page(section.title)
      const pair = figures.splice(0, figures[0]!.figure.wide === false && figures[1]?.figure.wide === false ? 2 : 1)
      const w = pair.length > 1 ? (FULL - 0.5) / 2 : FULL
      pair.forEach((f, i) => draw(slide, f, { x: LEFT + i * (w + 0.5), y: 1.6, w, h: 5.1 }))
    }
  }

  function draw(slide: Slide, { figure, number }: { figure: Figure; number: number }, box: Box) {
    const result = report.results[figure.result]!
    slide.addText([{ text: `${t('figure_n', { n: number })}  `, options: { color: MUTED } }, { text: figure.title, options: { bold: true, color: INK } }], { x: box.x, y: box.y, w: box.w, h: 0.4, margin: 0, fontSize: 13 })
    const below = figure.note ? 0.65 : 0
    if (figure.note) slide.addText(figure.note, { x: box.x, y: box.y + box.h - 0.6, w: box.w, h: 0.6, margin: 0, fontSize: 11, color: MUTED, valign: 'top' })
    const area = { ...box, y: box.y + 0.5, h: box.h - 0.5 - below }
    const shape = shapeOf(result)
    const views = viewsOf(result)
    const view = figure.view && views.includes(figure.view) ? figure.view : views[0]!
    if (!result.rows.length) slide.addText(t('no_rows'), { ...area, h: 0.5, margin: 0, fontSize: 12, color: MUTED })
    else if (result.rows.length === 1 && !shape.time && !shape.dimensions.length && !shape.currency) numbers(slide, result, area)
    else if (view === 'table' || view === 'pivot' || !shape.measures[0]) table(slide, result, view, area)
    else chart(slide, result, shape.measures[0], view, shape.currencies[0] ?? null, area)
  }

  function chart(slide: Slide, result: Result, measure: Column, view: View, currency: string | null, area: Box) {
    const data = chartData(result, measure, currency, result.before)
    const sideways = isSideways(data, view)
    // Bars that lie are drawn from the bottom up.
    const order = <T,>(list: T[]) => (sideways ? list.toReversed() : list)
    const labels = order(data.categories)
    const series = data.series.map((s) => ({ name: s.name, labels, values: order(s.values).map((v) => v ?? 0) }))
    const colours = data.series.map((s) => COLOURS[s.slot % COLOURS.length]!)
    if (data.before) {
      const old = { name: t(result.compare === 'year' ? 'before_year' : 'before_previous'), labels, values: order(data.before).map((v) => v ?? 0) }
      if (sideways) (series.unshift(old), colours.unshift('C3C8D1'))
      else (series.push(old), colours.push('C3C8D1'))
    }
    const kind = view === 'pie' ? deck.ChartType.doughnut : view === 'bar' ? deck.ChartType.bar : view === 'area' ? deck.ChartType.area : deck.ChartType.line
    const largest = Math.max(...series.flatMap((s) => s.values.map(Math.abs)))
    const code = data.rate ? '0%' : largest >= 10_000 && language().startsWith('zh') ? '0!.0,"万"' : largest >= 10_000 ? '#,##0,"K"' : '#,##0'
    slide.addChart(kind, series, {
      ...area,
      chartArea: { roundedCorners: false },
      catAxisLabelFontFace: font,
      valAxisLabelFontFace: font,
      legendFontFace: font,
      barDir: sideways ? 'bar' : 'col',
      barGapWidthPct: 60,
      chartColors: view === 'pie' ? COLOURS : colours,
      showLegend: series.length > 1 || view === 'pie',
      legendPos: view === 'pie' ? 'r' : 't',
      legendFontSize: 11,
      legendColor: MUTED,
      showPercent: view === 'pie',
      showValue: false,
      holeSize: 55,
      dataLabelColor: 'FFFFFF',
      dataLabelFontSize: 10,
      lineSize: 2.5,
      lineDataSymbolSize: 6,
      chartColorsOpacity: view === 'area' ? 45 : 100,
      catAxisLabelFontSize: 10,
      valAxisLabelFontSize: 10,
      catAxisLabelColor: MUTED,
      valAxisLabelColor: MUTED,
      valAxisLabelFormatCode: code,
      valAxisLineShow: false,
      valGridLine: { color: LINE, size: 0.75 },
      catGridLine: { style: 'none' },
    })
  }

  function numbers(slide: Slide, result: Result, area: Box) {
    const row = result.rows[0]!
    const old = result.before?.[0]
    const shown = result.columns.filter(isMeasure).slice(0, 9)
    const across = shown.length === 4 ? 2 : Math.min(3, shown.length)
    const w = (area.w - 0.2 * (across - 1)) / across
    const h = Math.min(1.5, (area.h - 0.2 * (Math.ceil(shown.length / across) - 1)) / Math.ceil(shown.length / across))
    shown.forEach((c, i) => {
      const value = row[c.name]
      const before = old?.[c.name]
      const lines: Words = [
        { text: columnLabel(c), options: { fontSize: 11, color: MUTED, breakLine: true } },
        { text: typeof value === 'number' ? formatNumber(value, c, row, c.format !== 'percent') : '–', options: { fontSize: w < 2 ? 18 : 24, bold: true, color: INK, breakLine: true } },
      ]
      if (typeof value === 'number' && typeof before === 'number' && (before || c.format === 'percent')) {
        const by = c.format === 'percent' ? t('points', { n: signed((value - before) * 100) }) : `${signed(((value - before) / Math.abs(before)) * 100)}%`
        lines.push({ text: `${t(result.compare === 'year' ? 'delta_year' : 'delta_previous')} ${by}`, options: { fontSize: 11, color: ACCENT } })
      }
      slide.addText(lines, { x: area.x + (i % across) * (w + 0.2), y: area.y + Math.floor(i / across) * (h + 0.2), w, h, fill: { color: SOFT }, margin: 8, valign: 'middle' })
    })
  }

  function table(slide: Slide, result: Result, view: View, area: Box) {
    const measure = result.columns.find(isMeasure)
    let head = result.columns.map((c) => ({ text: columnLabel(c), right: isMeasure(c) }))
    let body = result.rows.map((r) => result.columns.map((c) => formatCell(r[c.name], c, r, true)))
    if (view === 'pivot' && measure) {
      const { side, top, rows, columns, cells } = pivotOf(result)
      const across = columns.slice(0, 13 - side.length)
      head = [...side.map((c) => ({ text: columnLabel(c), right: false })), ...across.map(([, v]) => ({ text: formatCell(v, top), right: true }))]
      body = rows.map(([row, names]) => [
        ...names.map((n, i) => formatCell(n, side[i]!)),
        ...across.map(([key]) => {
          const cell = cells.get(`${row}\u0000${key}`)
          return cell ? formatCell(cell[measure.name], measure, cell, true) : '–'
        }),
      ])
    }
    const small = head.length > 8 ? 8 : head.length > 5 ? 10 : 12
    const cell = (text: string, right: boolean, extra = {}) => ({ text, options: { align: right ? ('right' as const) : ('left' as const), ...extra } })
    slide.addTable(
      [
        head.map((c) => cell(c.text, c.right, { bold: true, color: MUTED })),
        ...body.slice(0, ROWS).map((r) => r.map((v, i) => cell(v, head[i]!.right))),
      ],
      { x: area.x, y: area.y, w: area.w, fontSize: small, color: INK, border: { type: 'solid', pt: 0.5, color: LINE }, margin: 0.06, rowH: 0.33 },
    )
    if (body.length > ROWS)
      slide.addText(t('preview_of', { n: ROWS, all: body.length }), { x: area.x, y: area.y + area.h - 0.3, w: area.w, h: 0.3, margin: 0, fontSize: 10, color: MUTED })
  }

  download(`${report.title}.pptx`, await repaired((await deck.write({ outputType: 'blob' })) as Blob))
}

/** The library repeats the properties of a paragraph before each piece of its text. The format
 * allows them only at the start, and bullets get lost otherwise. */
async function repaired(file: Blob): Promise<Blob> {
  const { default: Zip } = await import('jszip')
  const zip = await Zip.loadAsync(file)
  for (const slide of zip.file(/^ppt\/slides\/slide\d+\.xml$/)) {
    const xml = await slide.async('string')
    zip.file(slide.name, xml.replace(/<\/a:r><a:pPr(?:[^>]*\/>|.*?<\/a:pPr>)/gs, '</a:r>'))
  }
  return zip.generateAsync({ type: 'blob', compression: 'DEFLATE', mimeType: file.type })
}

const signed = (n: number) => `${n > 0 ? '+' : ''}${n.toFixed(1)}`

/** The Markdown that reports use: paragraphs, lists and bold text. */
function words(source: string): Words {
  const out: Words = []
  for (const raw of source.split('\n')) {
    const line = raw.trim()
    if (!line) continue
    const item = /^(?:[-*]|\d+[.)])\s+/.exec(line)
    const numbered = /^\d/.test(line)
    const pieces = line.slice(item?.[0].length ?? 0).replace(/^#+\s*/, '').split('**')
    pieces.forEach((text, i) => {
      const last = i === pieces.length - 1
      if (!text && !last) return
      out.push({
        text: text.replaceAll('`', ''),
        options: {
          bold: i % 2 === 1,
          // Only the first piece of a line starts it.
          ...(item && out.at(-1)?.options?.breakLine !== false ? { bullet: numbered ? { type: 'number' } : true } : {}),
          breakLine: last,
        },
      })
    })
  }
  return out
}

/** Slides cannot be scrolled, so longer text gets smaller. */
function size(content: Words, box: Box): number {
  const all = content.map((p) => p.text ?? '').join('')
  const wide = [...all].reduce((n, c) => n + (c.charCodeAt(0) > 0x2e80 ? 1 : 0.55), 0)
  for (const pt of [20, 18, 16, 14, 13, 12, 11]) {
    const perLine = (box.w * 72) / pt
    const lines = wide / perLine + content.filter((p) => p.options?.breakLine).length * 0.9
    if (lines * pt * 1.7 < box.h * 72) return pt
  }
  return 10
}
