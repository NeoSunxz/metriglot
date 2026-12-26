import { lazy, Suspense, useMemo } from 'react'
import { api } from '../api'
import { count, language, moment, t } from '../i18n'
import { Card, Empty, Loaded, Page, personName, Table, useLoad } from '../ui'

const Chart = lazy(() => import('../result/Chart'))

interface Overview {
  totals: { questions: number; people: number; failed: number; tokens: number; ms: number | null; helpful: number; unhelpful: number }
  days: { day: string; questions: number }[]
  people: { name: string; questions: number; tokens: number }[]
  measures: { id: string; label: string; n: number }[]
  unanswered: { question: string; at: string; n: number }[]
}

export function OverviewPage() {
  const state = useLoad(() => api<Overview>('admin/overview'), language())
  return (
    <Page title={t('nav_overview')} lead={t('last_30')}>
      <Loaded state={state}>{(data) => <Content data={data} />}</Loaded>
    </Page>
  )
}

function Content({ data }: { data: Overview }) {
  const { totals } = data
  const days = useMemo(() => {
    const show = new Intl.DateTimeFormat(language(), { month: 'numeric', day: 'numeric', timeZone: 'UTC' })
    return {
      categories: data.days.map((d) => show.format(new Date(d.day.slice(0, 10)))),
      keys: data.days.map((d) => d.day),
      dated: true,
      series: [{ name: t('questions'), key: '', slot: 0, values: data.days.map((d) => d.questions) }],
      hidden: 0,
      format: (v: number) => (Number.isInteger(v) ? count(v) : ''),
    }
  }, [data])
  const share = totals.questions ? totals.failed / totals.questions : 0
  const tiles: [string, string][] = [
    [t('questions'), count(totals.questions)],
    [t('people'), count(totals.people)],
    [t('typical_time'), totals.ms ? `${(totals.ms / 1000).toFixed(1)} s` : '–'],
    [t('failed_rate'), new Intl.NumberFormat(language(), { style: 'percent', maximumFractionDigits: 1 }).format(share)],
    [t('feedback_ratio'), `${totals.helpful} / ${totals.unhelpful}`],
    [t('token_use'), count(totals.tokens)],
  ]
  const most = Math.max(1, ...data.measures.map((m) => m.n))
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {tiles.map(([label, value]) => (
          <Card key={label} className="p-4">
            <div className="text-[13px] text-muted">{label}</div>
            <div className="text-2xl font-semibold tabular-nums">{value}</div>
          </Card>
        ))}
      </div>
      <Card>
        <h2 className="mb-3 font-semibold">{t('questions_per_day')}</h2>
        <Suspense fallback={<div style={{ height: 220 }} />}><Chart data={days} view="bar" height={220} upright /></Suspense>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 font-semibold">{t('top_measures')}</h2>
          {!data.measures.length && <Empty>{t('nothing_yet')}</Empty>}
          <ul className="flex flex-col gap-2.5 text-sm">
            {data.measures.map((m) => (
              <li key={m.id} className="flex flex-col gap-1">
                <span className="flex justify-between gap-3"><span>{m.label}</span><span className="tabular-nums">{m.n}</span></span>
                <span className="h-1.5 rounded-full bg-accent" style={{ width: `${(100 * m.n) / most}%` }} />
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <h2 className="mb-3 font-semibold">{t('top_people')}</h2>
          {data.people.length ? (
            <Table head={[t('name'), t('questions'), t('token_use')]}>
              {data.people.map((p, i) => (
                <tr key={i}>
                  <td>{personName(p.name)}</td>
                  <td className="tabular-nums">{p.questions}</td>
                  <td className="tabular-nums">{count(p.tokens)}</td>
                </tr>
              ))}
            </Table>
          ) : <Empty>{t('nothing_yet')}</Empty>}
        </Card>
      </div>
      <Card>
        <h2 className="font-semibold">{t('unanswered')}</h2>
        <p className="mb-3 text-[13px] text-muted">{t('unanswered_lead')}</p>
        {data.unanswered.length ? (
          <ul className="flex flex-col text-sm">
            {data.unanswered.map((u) => (
              <li key={u.question} className="flex flex-wrap justify-between gap-x-4 border-t py-2.5">
                <span className="wrap-anywhere">{u.question}{u.n > 1 && ` ×${u.n}`}</span>
                <span className="text-[13px] text-muted">{moment(u.at)}</span>
              </li>
            ))}
          </ul>
        ) : <Empty>{t('nothing_yet')}</Empty>}
      </Card>
    </>
  )
}
