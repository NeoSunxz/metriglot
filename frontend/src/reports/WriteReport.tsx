import { useState } from 'react'
import { api } from '../api'
import { ask } from '../chat/threads'
import { t } from '../i18n'
import { go } from '../router'
import { Button, cx, failed, Field, INPUT, Modal, useMe } from '../ui'

const IDEAS = ['report_month', 'report_quarter', 'report_profit'] as const

/** Ask for a report in a new chat, where people can watch how it is made and ask for changes. */
export function WriteReport({ again, onClose }: { again?: string; onClose: () => void }) {
  const me = useMe()
  const [what, setWhat] = useState(again ?? '')
  const [busy, setBusy] = useState(false)

  function write() {
    onClose()
    go('')
    void ask('', { text: again !== undefined ? what.trim() : t('write_about', { what: what.trim() }) })
  }

  async function blank() {
    setBusy(true)
    try {
      const { id } = await api<{ id: string }>('report/save', { title: t('untitled_report') })
      go(`reports/${id}/edit`)
    } catch (e) {
      failed(e)
      setBusy(false)
    }
  }

  return (
    <Modal title={t(again !== undefined ? 'write_again' : 'write_report')} onClose={onClose}>
      {me.ai ? (
        <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), write())}>
          {again !== undefined && <p className="text-sm text-muted">{t('write_again_lead')}</p>}
          <Field label={t('report_about')}>
            <textarea autoFocus required rows={3} maxLength={3500} value={what} onChange={(e) => setWhat(e.target.value)} placeholder={t('report_about_hint')} className={cx(INPUT, 'py-2')} />
          </Field>
          {again === undefined && (
            <div className="flex flex-col items-start gap-1.5">
              {IDEAS.map((k) => (
                <button key={k} type="button" onClick={() => setWhat(t(k))} className="rounded-full border px-3 py-1.5 text-left text-[13px] hover:border-accent hover:bg-soft">{t(k)}</button>
              ))}
            </div>
          )}
          <p className="text-[13px] text-muted">{t('takes_minutes')}</p>
          <div className="flex flex-wrap justify-end gap-2">
            {again === undefined && <Button look="quiet" className="mr-auto" disabled={busy} onClick={blank}>{t('start_blank')}</Button>}
            <Button look="primary" type="submit" disabled={!what.trim()}>{t('write_with_ai')}</Button>
          </div>
        </form>
      ) : (
        <>
          <p className="text-sm text-muted">{t('ai_off')} {t(me.user!.role === 'admin' ? 'ai_off_lead' : 'ai_off_user')}</p>
          <div className="flex justify-end"><Button look="primary" disabled={busy} onClick={blank}>{t('start_blank')}</Button></div>
        </>
      )}
    </Modal>
  )
}
