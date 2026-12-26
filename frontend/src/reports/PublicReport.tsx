import { FileDown, Presentation } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { moment, t } from '../i18n'
import { Button, Loaded, useLoad } from '../ui'
import { ReportView } from './ReportView'
import type { PublicReport as Shown } from './types'
import { usePptx } from './usePptx'

/** What people without an account see behind a link: the report and nothing else. */
export function PublicReport({ token }: { token: string }) {
  const state = useLoad(() => api<Shown>('public/report', { token }), token)
  const report = state.data
  const { busy, save } = usePptx()
  const [name] = useState(document.title)
  useEffect(() => {
    if (report) document.title = report.title
    return () => void (document.title = name)
  }, [report, name])
  return (
    <div className="print-page h-dvh overflow-y-auto">
      <div className="no-print sticky top-0 z-20 flex items-center gap-2 border-b bg-panel px-4 py-2 sm:px-8">
        <img src="/icon.svg" alt="" className="size-7" />
        <span className="font-bold">Metriglot</span>
        {report && (
          <>
            <span className="ml-2 min-w-0 flex-1 truncate text-[13px] text-muted max-sm:invisible">{t('valid_until', { at: moment(report.expires_at) })}</span>
            <Button small disabled={busy} onClick={() => void save(report)}><Presentation size={15} />PPT</Button>
            <Button small onClick={() => window.print()}><FileDown size={15} />PDF</Button>
          </>
        )}
      </div>
      <Loaded state={state}>{(report) => <ReportView report={report} />}</Loaded>
    </div>
  )
}
