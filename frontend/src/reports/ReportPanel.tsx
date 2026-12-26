import { FileDown, Maximize2, Presentation, Share2, Undo2, X } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { failed, IconButton, Loaded, toast, useLoad, useMe } from '../ui'
import { ReportView } from './ReportView'
import { ShareReport } from './ShareReport'
import type { Report } from './types'
import { usePptx } from './usePptx'

const LINK = 'flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] text-muted hover:bg-soft hover:text-ink disabled:opacity-45'

/** A report next to the conversation it came from. `stamp` changes when the AI changed it. */
export function ReportPanel({ id, stamp, onClose }: { id: string; stamp: number; onClose: () => void }) {
  const state = useLoad(() => api<Report>('report', { id }), `${id} ${stamp}`)
  const me = useMe()
  const report = state.data
  const [busy, setBusy] = useState(false)
  const [sharing, setSharing] = useState(false)
  const { busy: writing, save } = usePptx()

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
        {report?.can_undo && report.mine && <IconButton label={t('undo_version')} disabled={busy} onClick={undo}><Undo2 size={16} /></IconButton>}
        <a href={`#/reports/${id}/print`} title={t('export_pdf')} className={LINK}><FileDown size={15} />PDF</a>
        <button type="button" disabled={!report || writing} title={t('export_ppt')} onClick={() => void save(report!)} className={LINK}><Presentation size={15} />PPT</button>
        {report?.mine && me.user!.role !== 'guest' && <button type="button" onClick={() => setSharing(true)} className={LINK}><Share2 size={15} />{t('share_do')}</button>}
        <a href={`#/reports/${id}`} title={t('open_report')} aria-label={t('open_report')} className={LINK}><Maximize2 size={15} /></a>
        <IconButton label={t('close')} onClick={onClose}><X size={18} /></IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <Loaded state={state}>{(report) => <ReportView report={report} aside />}</Loaded>
      </div>
      {report?.mine && <p className="border-t px-6 py-3 text-[13px] text-muted">{t('change_by_chat')}</p>}
      {sharing && report && <ShareReport report={report} onChanged={state.reload} onClose={() => setSharing(false)} />}
    </aside>
  )
}
