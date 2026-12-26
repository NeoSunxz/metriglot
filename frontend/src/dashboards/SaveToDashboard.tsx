import { useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { go } from '../router'
import { Button, failed, Field, Input, Loaded, Modal, Select, toast, useLoad } from '../ui'
import type { Dashboard, DashboardEntry, Item } from './types'


export function SaveToDashboard({ title, view, request, onClose }: Item & { onClose: () => void }) {
  const state = useLoad(() => api<{ dashboards: DashboardEntry[] }>('dashboards'), '')
  return (
    <Modal title={t('add_to_dashboard')} onClose={onClose}>
      <Loaded state={state}>
        {({ dashboards }) => <Form dashboards={dashboards.filter((r) => r.mine)} item={{ title, view, request }} onClose={onClose} />}
      </Loaded>
    </Modal>
  )
}

function Form({ dashboards, item, onClose }: { dashboards: DashboardEntry[]; item: Item; onClose: () => void }) {
  const [target, setTarget] = useState(dashboards[0]?.id ?? '')
  const [name, setName] = useState('')
  const [title, setTitle] = useState(item.title)
  const [busy, setBusy] = useState(false)

  async function save() {
    setBusy(true)
    try {
      const single = !item.request.dimensions?.length && !item.request.time?.grain && item.request.measures.length === 1
      const entry = { ...item, title: title.trim(), ...(single ? { view: 'number' as const } : {}) }
      let body: object = { title: name.trim(), items: [entry], settings: {} }
      let shown = name.trim()
      if (target) {
        const old = await api<Dashboard>('dashboard', { id: target })
        body = { id: target, title: old.title, shared: old.shared, settings: old.settings, items: [...old.items, entry] }
        shown = old.title
      }
      const { id } = await api<{ id: string }>('dashboard/save', body)
      toast(t('added', { title: shown }), { label: t('open'), run: () => go(`dashboards/${id}`) })
      onClose()
    } catch (e) {
      failed(e)
      setBusy(false)
    }
  }

  return (
    <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void save())}>
      {dashboards.length > 0 && (
        <Field label={t('which_dashboard')}>
          <Select value={target} onChange={(e) => setTarget(e.target.value)}>
            {dashboards.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
            <option value="">+ {t('new_dashboard')}</option>
          </Select>
        </Field>
      )}
      {!target && (
        <Field label={t('dashboard_name')}>
          <Input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
      )}
      <Field label={t('result_name')}>
        <Input required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <div className="flex justify-end gap-2">
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button look="primary" type="submit" disabled={busy}>{t('save')}</Button>
      </div>
    </form>
  )
}
