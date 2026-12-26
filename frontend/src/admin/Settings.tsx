import { useState } from 'react'
import { api, type AiModel } from '../api'
import { ModelOptions } from '../ModelOptions'
import { t } from '../i18n'
import { Button, Card, cx, failed, Field, Input, INPUT, Loaded, Page, Select, toast, useLoad } from '../ui'

interface Settings {
  model: string | null
  models: AiModel[]
  service: string | null
  daily_questions: number
  daily_tokens: number
  public_links: boolean
  notes: string
  starters: string[]
}

export function SettingsPage({ onChanged }: { onChanged: () => void }) {
  const state = useLoad(() => api<Settings>('admin/settings'), '')
  return (
    <Page title={t('nav_settings')} lead={t('settings_lead')}>
      <Loaded state={state}>{(data) => <Form initial={data} onChanged={onChanged} />}</Loaded>
    </Page>
  )
}

function Form({ initial, onChanged }: { initial: Settings; onChanged: () => void }) {
  const [s, setS] = useState(initial)
  const [starters, setStarters] = useState(initial.starters.join('\n'))
  const [testing, setTesting] = useState(false)
  const set = (change: Partial<Settings>) => setS({ ...s, ...change })

  async function save() {
    const { model, daily_questions, daily_tokens, public_links, notes } = s
    const lines = starters.split('\n').map((l) => l.trim()).filter(Boolean).slice(0, 8)
    try {
      await api('admin/settings/save', { model, daily_questions, daily_tokens, public_links, notes, starters: lines })
      toast(t('saved'))
      onChanged()
    } catch (e) {
      failed(e)
    }
  }
  async function test() {
    setTesting(true)
    try {
      const { ms } = await api<{ ms: number }>('admin/ai/test', { model: s.model })
      toast(t('test_ok', { ms }))
    } catch (e) {
      failed(e)
    }
    setTesting(false)
  }

  return (
    <form className="flex max-w-3xl flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void save())}>
      <Card className="flex flex-col gap-4">
        <div>
          <h2 className="font-semibold">{t('ai_service')}{s.service && <span className="ml-2 font-normal text-muted">{s.service}</span>}</h2>
          <p className="text-[13px] text-muted">{t(s.service ? 'ai_service_lead' : 'ai_off_lead')}</p>
        </div>
        {s.service && (
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-60 flex-1">
              <Field label={t('default_model')} hint={s.models.some((m) => m.input !== undefined) ? t('model_prices') : undefined}>
                <Select value={s.model ?? ''} onChange={(e) => set({ model: e.target.value })}><ModelOptions models={s.models} prices /></Select>
              </Field>
            </div>
            <Button onClick={test} disabled={testing} className={cx('sm:mt-[26px]', testing && 'working')}>{t('test')}</Button>
          </div>
        )}
        <Field label={t('daily_limit')}>
          <Input type="number" min={1} max={100000} required value={s.daily_questions} onChange={(e) => set({ daily_questions: e.target.valueAsNumber || 1 })} className="max-w-40" />
        </Field>
        <Field label={t('daily_tokens')} hint={t('daily_tokens_hint')}>
          <Input type="number" min={0} max={1000000000} step={100000} required value={s.daily_tokens} onChange={(e) => set({ daily_tokens: e.target.valueAsNumber || 0 })} className="max-w-40" />
        </Field>
      </Card>
      <Card>
        <Field label={t('business_notes')} hint={t('business_notes_lead')}>
          <textarea rows={7} maxLength={8000} value={s.notes} onChange={(e) => set({ notes: e.target.value })} className={cx(INPUT, 'py-2')} />
        </Field>
      </Card>
      <Card>
        <Field label={t('starter_questions')} hint={t('starter_questions_lead')}>
          <textarea rows={5} value={starters} onChange={(e) => setStarters(e.target.value)} className={cx(INPUT, 'py-2')} />
        </Field>
      </Card>
      <Card>
        <label className="flex items-start gap-3 text-sm">
          <input type="checkbox" checked={s.public_links} onChange={(e) => set({ public_links: e.target.checked })} className="mt-1 size-4 accent-(--accent)" />
          <span className="flex flex-col gap-0.5">
            <span className="font-medium">{t('members_may_link')}</span>
            <span className="text-[13px] text-muted">{t('members_may_link_hint')}</span>
          </span>
        </label>
      </Card>
      <div><Button look="primary" type="submit">{t('save')}</Button></div>
    </form>
  )
}
