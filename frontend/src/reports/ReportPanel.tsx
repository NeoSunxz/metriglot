import { FileDown, Maximize2, Undo2, X } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { failed, IconButton, Loaded, toast, useLoad } from '../ui'
import { ReportView } from './ReportView'
import type { Report } from './types'

/** A report next to the conversation it came from. `stamp` changes when the AI changed it. */
export function ReportPanel({ id, stamp, onClose }: { id: string; stamp: number; onClose: () => void }) {
  const state = useLoad(() => api<Report>('report', { id }), `${id} ${stamp}`)
  const [busy, setBusy] = useState(false)

  async function undo() {
    setBusy(true)
    try {
      await api('report/undo', { id })
      toast(t('undone'))
      state.reload()
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <aside aria-label={t('reports')} className="no-print fixed inset-y-0 right-0 z-30 flex w-full flex-col border-l bg-panel shadow-xl sm:w-[520px] xl:static xl:w-[42%] xl:max-w-[640px] xl:shrink-0 xl:shadow-none">
      <div className="flex items-center gap-1 border-b py-2 pr-2 pl-6">
        <span className="mr-auto text-sm font-semibold">{t('reports')}</span>
        {state.data?.can_undo && state.data.mine && <IconButton label={t('undo_version')} disabled={busy} onClick={undo}><Undo2 size={17} /></IconButton>}
        <a href={`#/reports/${id}`} title={t('open_report')} aria-label={t('open_report')} className="inline-flex size-8 items-center justify-center rounded-lg text-muted hover:bg-soft hover:text-ink"><Maximize2 size={16} /></a>
        <a href={`#/reports/${id}/print`} title={t('export_pdf')} aria-label={t('export_pdf')} className="inline-flex size-8 items-center justify-center rounded-lg text-muted hover:bg-soft hover:text-ink"><FileDown size={17} /></a>
        <IconButton label={t('close')} onClick={onClose}><X size={18} /></IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <Loaded state={state}>{(report) => <ReportView report={report} aside />}</Loaded>
      </div>
      {state.data?.mine && <p className="border-t px-6 py-3 text-[13px] text-muted">{t('change_by_chat')}</p>}
    </aside>
  )
}
