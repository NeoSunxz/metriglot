import { RefreshCw, ThumbsDown, ThumbsUp } from 'lucide-react'
import { plain } from '../chat/marks'
import { api, type Part, type QueryRequest } from '../api'
import { moment, t } from '../i18n'
import { describeQuery, describeScope } from '../result/format'
import { Badge, Button, Card, Empty, Loaded, Page, personName, Table, useLoad, useMe } from '../ui'

interface Feedback {
  id: number
  rating: number
  comment: string
  rated_at: string
  question: string | null
  answer: string
  parts: Part[]
  name: string
}

export function FeedbackPage() {
  const { model } = useMe()
  const state = useLoad(() => api<{ feedback: Feedback[] }>('admin/feedback'), '')
  return (
    <Page title={t('nav_feedback')} lead={t('feedback_lead')}>
      <Loaded state={state}>
        {({ feedback }) => feedback.length ? (
          <div className="flex flex-col gap-3">
            {feedback.map((f) => (
              <Card key={f.id} className="flex flex-col gap-2 text-sm">
                <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
                  {f.rating > 0
                    ? <Badge tone="good"><ThumbsUp size={12} className="mr-1 inline" />{t('helpful')}</Badge>
                    : <Badge tone="bad"><ThumbsDown size={12} className="mr-1 inline" />{t('not_helpful')}</Badge>}
                  {personName(f.name)} · {moment(f.rated_at)}
                </div>
                {f.comment && <p className="font-medium wrap-anywhere">{f.comment}</p>}
                <p><span className="text-muted">{t('asked')}: </span>{f.question}</p>
                <details>
                  <summary className="text-accent">{plain(f.answer).slice(0, 80) || t('show_sql')}…</summary>
                  <p className="mt-2 whitespace-pre-wrap">{plain(f.answer)}</p>
                  {f.parts.map((p, i) => p.type === 'query' && !p.error && (
                    <div key={i} className="mt-2">
                      <p className="text-muted">{describeQuery(p.request, model)} · {describeScope(p.request, model)}</p>
                      <pre className="mt-1 max-h-60 overflow-auto rounded-lg bg-fill p-3 font-mono text-xs">{p.sql}</pre>
                    </div>
                  ))}
                </details>
              </Card>
            ))}
          </div>
        ) : <Card><Empty>{t('nothing_yet')}</Empty></Card>}
      </Loaded>
    </Page>
  )
}

interface Entry {
  at: string
  source: string
  who: string | null
  login: string
  question: string | null
  request: QueryRequest | null
  sql: string | null
  error: string | null
  rows: number | null
  ms: number | null
}

export function LogPage() {
  const { model } = useMe()
  const state = useLoad(() => api<{ queries: Entry[] }>('log'), '')
  const source = (s: string) => t(s === 'agent' ? 'source_agent' : s === 'report' ? 'source_report' : s === 'dashboard' ? 'source_dashboard' : 'source_page')
  return (
    <Page title={t('nav_log')} lead={t('log_lead')} actions={<Button onClick={state.reload}><RefreshCw size={16} />{t('refresh')}</Button>}>
      <Card>
        <Loaded state={state}>
          {({ queries }) => queries.length ? (
            <Table head={[t('when'), t('who'), t('asked'), t('status'), t('duration')]}>
              {queries.map((q, i) => (
                <tr key={i}>
                  <td className="whitespace-nowrap">{moment(q.at)}</td>
                  <td className="whitespace-nowrap">{q.who === null && q.source === 'page' ? t('visitor') : q.who === null ? '–' : personName(q.who)}<div className="text-[13px] text-muted">{source(q.source)} · {q.login}</div></td>
                  <td className="min-w-64">
                    {q.question && <div className="wrap-anywhere">{q.question}</div>}
                    <div className="text-[13px] text-muted">{q.request ? describeQuery(q.request, model) : t('no_query')}</div>
                    {q.sql && (
                      <details className="text-[13px]">
                        <summary className="text-accent">{t('show_sql')}</summary>
                        <pre className="mt-1 max-w-xl overflow-auto rounded-lg bg-fill p-3 font-mono text-xs whitespace-pre-wrap">{q.sql}</pre>
                      </details>
                    )}
                  </td>
                  <td>{q.error ? <Badge tone="bad">{q.error}</Badge> : q.request ? <Badge tone="good">{t('rows_n', { n: q.rows ?? 0 })}</Badge> : '–'}</td>
                  <td className="whitespace-nowrap tabular-nums">{q.ms === null ? '–' : `${q.ms} ms`}</td>
                </tr>
              ))}
            </Table>
          ) : <Empty>{t('nothing_yet')}</Empty>}
        </Loaded>
      </Card>
    </Page>
  )
}
