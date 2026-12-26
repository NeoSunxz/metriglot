import { Copy, Link2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { moment, t } from '../i18n'
import { Button, copyText, failed, IconButton, Input, Modal, useMe } from '../ui'
import type { Report, ShareLink } from './types'

const DAYS = [7, 30, 90]

/** Who else may read a report: colleagues with an account, or anyone with a link. */
export function ShareReport({ report, onChanged, onClose }: { report: Report; onChanged: () => void; onClose: () => void }) {
  const me = useMe()
  const [shared, setShared] = useState(report.shared)
  const [link, setLink] = useState<ShareLink | null>(report.link ?? null)
  const [address, setAddress] = useState('')
  const [days, setDays] = useState(30)
  const [busy, setBusy] = useState(false)

  async function attempt(work: () => Promise<void>) {
    setBusy(true)
    try {
      await work()
      onChanged()
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }
  const share = (wanted: boolean) => attempt(async () => {
    await api('report/share', { id: report.id, shared: wanted })
    setShared(wanted)
  })
  const change = (days: number) => attempt(async () => {
    const made = await api<{ token?: string; link: ShareLink | null }>('report/link', { id: report.id, days })
    setLink(made.link)
    setAddress(made.token ? `${window.location.origin}/#/s/${made.token}` : '')
  })

  return (
    <Modal title={t('share_report')} onClose={onClose}>
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" checked={shared} disabled={busy || (!shared && !report.mine)} onChange={(e) => void share(e.target.checked)} className="mt-1 size-4 accent-(--accent)" />
        <span className="flex flex-col gap-0.5">
          <span className="font-medium">{t('share_colleagues')}</span>
          <span className="text-[13px] text-muted">{t('share_report_lead')}</span>
        </span>
      </label>
      <div className="flex flex-col gap-3 border-t pt-4 text-sm">
        <div className="flex flex-col gap-0.5">
          <span className="font-medium">{t('share_link')}</span>
          <span className="text-[13px] text-muted">{t(me.can_link ? 'share_link_lead' : 'share_link_off')}</span>
        </div>
        {address && (
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center gap-1">
              <Input readOnly value={address} aria-label={t('share_link')} onFocus={(e) => e.target.select()} />
              <IconButton label={t('copy')} onClick={() => void copyText(address)}><Copy size={16} /></IconButton>
            </div>
            <span className="text-[13px] text-muted">{t('link_once')}</span>
          </div>
        )}
        {link && <p className="text-[13px] text-muted">{t('link_state', { at: moment(link.expires_at), n: link.opened })}</p>}
        <div className="flex flex-wrap items-center gap-2">
          {me.can_link && report.mine && (
            <>
              <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label={t('link_days')} className="h-10 rounded-lg border bg-panel px-3">
                {DAYS.map((n) => <option key={n} value={n}>{t('valid_days', { n })}</option>)}
              </select>
              <Button disabled={busy} onClick={() => void change(days)}><Link2 size={16} />{t(link ? 'link_again' : 'link_make')}</Button>
            </>
          )}
          {link && <Button look="quiet" disabled={busy} onClick={() => void change(0)}>{t('link_end')}</Button>}
        </div>
      </div>
    </Modal>
  )
}
