import { Loader2, Table2, X } from 'lucide-react'
import { useState } from 'react'
import type { Attached, Result } from '../api'
import { t } from '../i18n'
import { DataTable } from '../result/DataTable'
import { cx, Modal } from '../ui'

/** Pictures and tables of a question. With `onRemove` they are not sent yet. */
export function Files({ files, loading = 0, onRemove }: { files: Attached[]; loading?: number; onRemove?: (id: string) => void }) {
  const [open, setOpen] = useState<Attached | null>(null)
  if (!files.length && !loading) return null
  return (
    <div className="flex flex-wrap gap-2">
      {files.map((f) => (
        <div key={f.id} className="relative flex items-center rounded-xl bg-fill text-left text-[13px]">
          <button type="button" onClick={() => setOpen(f)} title={f.name} className="flex min-w-0 items-center gap-2 rounded-xl">
            {f.type === 'image' ? (
              <img src={`/api/attachment/${f.id}`} alt={f.name} className={onRemove ? 'size-14 rounded-xl object-cover' : 'max-h-52 max-w-72 rounded-xl object-contain'} />
            ) : (
              <span className="flex items-center gap-2 px-3 py-2">
                <Table2 size={16} className="shrink-0 text-accent" />
                <span className="max-w-52 truncate">{f.name}</span>
                <span className="shrink-0 text-muted">{t(f.truncated ? 'first_rows_n' : 'rows_n', { n: f.count })}</span>
              </span>
            )}
          </button>
          {onRemove && (
            <button
              type="button"
              aria-label={t('remove_file')}
              title={t('remove_file')}
              onClick={() => onRemove(f.id)}
              className={cx('flex size-6 items-center justify-center rounded-full text-muted hover:text-ink', f.type === 'image' ? 'absolute -top-2 -right-2 border bg-panel' : 'mr-1.5')}
            >
              <X size={13} />
            </button>
          )}
        </div>
      ))}
      {loading > 0 && <span className="flex items-center gap-2 rounded-xl bg-fill px-3 py-2 text-[13px] text-muted"><Loader2 size={15} className="animate-spin" />{t('reading_file')}</span>}
      {open && (
        <Modal wide title={open.name} onClose={() => setOpen(null)}>
          {open.type === 'image' ? (
            <img src={`/api/attachment/${open.id}`} alt={open.name} className="mx-auto max-h-[75vh] rounded-lg object-contain" />
          ) : (
            <>
              <DataTable result={asResult(open)} pageSize={20} />
              {open.count > open.rows.length && <p className="text-[13px] text-muted">{t('preview_of', { n: open.rows.length, all: open.count })}</p>}
            </>
          )}
        </Modal>
      )}
    </div>
  )
}

const asResult = (table: Extract<Attached, { type: 'table' }>): Result => ({
  request: { measures: [] }, rows: table.rows, truncated: false, sql: '',
  columns: table.columns.map((c) => (c.type === 'number' ? { format: 'number', ...c } : c)),
})
