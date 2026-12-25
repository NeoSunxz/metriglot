import { useState } from 'react'
import { api, type QueryRequest, type View } from '../api'
import { t } from '../i18n'
import { go } from '../router'
import { Button, failed, Field, Input, Loaded, Modal, Select, toast, useLoad } from '../ui'

export interface ReportEntry {
  id: string
  title: string
  author: string
  shared: boolean
  mine: boolean
  updated_at: string
  items: number
}

export interface SavedItem {
  title: string
  request: QueryRequest
  view?: View
}

export function SaveToReport({ title, view, request, onClose }: SavedItem & { onClose: () => void }) {
  const state = useLoad(() => api<{ reports: ReportEntry[] }>('reports'), '')
  return (
    <Modal title={t('add_to_report')} onClose={onClose}>
      <Loaded state={state}>
        {({ reports }) => <Form reports={reports.filter((r) => r.mine)} item={{ title, view, request }} onClose={onClose} />}
      </Loaded>
    </Modal>
  )
}

function Form({ reports, item, onClose }: { reports: ReportEntry[]; item: SavedItem; onClose: () => void }) {
  const [target, setTarget] = useState(reports[0]?.id ?? '')
  const [name, setName] = useState('')
  const [title, setTitle] = useState(item.title)
  const [busy, setBusy] = useState(false)

  async function save() {
    setBusy(true)
    try {
      const entry = { ...item, title: title.trim() }
      let body: object = { title: name.trim(), items: [entry] }
      let shown = name.trim()
      if (target) {
        const old = await api<{ title: string; shared: boolean; items: SavedItem[] }>('report', { id: target })
        body = { id: target, title: old.title, shared: old.shared, items: [...old.items, entry] }
        shown = old.title
      }
      const { id } = await api<{ id: string }>('report/save', body)
      toast(t('added', { title: shown }), { label: t('open'), run: () => go(`reports/${id}`) })
      onClose()
    } catch (e) {
      failed(e)
      setBusy(false)
    }
  }

  return (
    <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void save())}>
      {reports.length > 0 && (
        <Field label={t('which_report')}>
          <Select value={target} onChange={(e) => setTarget(e.target.value)}>
            {reports.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
            <option value="">+ {t('new_report')}</option>
          </Select>
        </Field>
      )}
      {!target && (
        <Field label={t('report_name')}>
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
