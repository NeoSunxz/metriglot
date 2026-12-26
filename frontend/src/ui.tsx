import { X } from 'lucide-react'
import {
  createContext, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type RefObject, type SelectHTMLAttributes,
} from 'react'
import type { Me } from './api'
import { t } from './i18n'

export const MeContext = createContext<Me | null>(null)
export const useMe = () => useContext(MeContext)!

export const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(' ')

const LOOKS = {
  primary: 'bg-accent text-on-accent hover:bg-accent-strong',
  plain: 'border bg-panel hover:bg-soft',
  quiet: 'text-muted hover:bg-soft hover:text-ink',
  danger: 'bg-warn text-panel hover:opacity-90',
}

export function Button({
  look = 'plain', small, className, ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { look?: keyof typeof LOOKS; small?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      className={cx(
        'inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:opacity-45',
        small ? 'min-h-8 px-2.5 text-[13px]' : 'min-h-10 px-4 text-sm',
        LOOKS[look],
        className,
      )}
    />
  )
}

export function IconButton({
  label, className, ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className={cx(
        'inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-soft hover:text-ink disabled:opacity-45',
        className,
      )}
    />
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="font-medium">{label}</span>
      {children}
      {hint && <span className="text-[13px] text-muted">{hint}</span>}
    </label>
  )
}

export const INPUT =
  'min-h-10 w-full rounded-lg border bg-panel px-3 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20'

export const Input = ({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) => (
  <input {...rest} className={cx(INPUT, className)} />
)

export const Select = ({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) => (
  <select {...rest} className={cx(INPUT, 'pr-8', className)} />
)

export function Modal({ title, wide, onClose, children }: { title: string; wide?: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => ref.current?.showModal(), [])
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onClose={onClose}
      onMouseDown={(e) => e.target === ref.current && ref.current?.close()}
      className={cx(wide ? 'w-[min(900px,calc(100vw-2rem))]' : 'w-[min(480px,calc(100vw-2rem))]', 'm-auto rounded-2xl border bg-panel p-0 text-ink shadow-xl')}
    >
      <div className="flex flex-col gap-4 p-5">
        <div className="flex items-center justify-between gap-4">
          <h2 id={id} className="min-w-0 text-lg font-semibold wrap-anywhere">{title}</h2>
          <IconButton label={t('close')} onClick={() => ref.current?.close()}><X size={18} /></IconButton>
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function Confirm({
  title, children, action, onConfirm, onClose,
}: { title: string; children: ReactNode; action: string; onConfirm: () => void; onClose: () => void }) {
  return (
    <Modal title={title} onClose={onClose}>
      <p className="text-sm text-muted">{children}</p>
      <div className="flex justify-end gap-2">
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button look="danger" onClick={() => (onConfirm(), onClose())}>{action}</Button>
      </div>
    </Modal>
  )
}

type Notice = { text: string; bad?: boolean; action?: { label: string; run: () => void } }
let notify: (n: Notice) => void = () => {}
export const toast = (text: string, action?: Notice['action']) => notify({ text, action })
export const failed = (e: unknown) => notify({ text: e instanceof Error ? e.message : String(e), bad: true })

export function Toasts() {
  const [notice, setNotice] = useState<Notice | null>(null)
  useEffect(() => {
    notify = setNotice
  }, [])
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(null), 6000)
    return () => clearTimeout(timer)
  }, [notice])
  return (
    <div role="status" className="pointer-events-none fixed inset-x-4 top-4 z-50 flex justify-center">
      {notice && (
        <div
          className={cx(
            'pointer-events-auto flex max-w-lg items-center gap-4 rounded-xl px-4 py-3 text-sm shadow-lg',
            notice.bad ? 'bg-warn text-panel' : 'bg-ink text-panel',
          )}
        >
          <span>{notice.text}</span>
          {notice.action && (
            <button
              type="button"
              className="font-semibold underline underline-offset-4"
              onClick={() => (notice.action!.run(), setNotice(null))}
            >
              {notice.action.label}
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** The built-in administrator and visitors have no name of their own. */
export const personName = (name: string | null) =>
  name === 'guest' ? t('visitor') : !name || name === 'admin' ? t('administrator') : name

export async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    toast(t('copied'))
  } catch {
    // Browsers allow this only on https and localhost. The older way still works elsewhere.
    const box = document.createElement('textarea')
    box.value = text
    box.className = 'fixed opacity-0'
    ;(document.querySelector('dialog[open]') ?? document.body).append(box)
    box.select()
    const done = document.execCommand('copy')
    box.remove()
    toast(t(done ? 'copied' : 'copy_failed'))
  }
}

export function Page({ title, lead, actions, wide, children }: {
  title: string; lead?: string; actions?: ReactNode; wide?: boolean; children: ReactNode
}) {
  return (
    <div className="print-page h-full overflow-y-auto">
      <div className={cx('mx-auto flex flex-col gap-6 px-4 py-6 sm:px-8 sm:py-8', wide ? 'max-w-[1720px]' : 'max-w-6xl')}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex max-w-2xl flex-col gap-1.5">
            <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
            {lead && <p className="text-sm text-muted">{lead}</p>}
          </div>
          {actions && <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
        {children}
      </div>
    </div>
  )
}

/** Close something that opened when people click elsewhere or press Escape. */
export function useDismiss(open: boolean, box: RefObject<HTMLElement | null>, close: () => void) {
  const latest = useRef(close)
  latest.current = close
  useEffect(() => {
    if (!open) return
    const leave = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !box.current?.contains(e.target as Node)) latest.current()
    }
    document.addEventListener('mousedown', leave)
    document.addEventListener('keydown', leave)
    return () => {
      document.removeEventListener('mousedown', leave)
      document.removeEventListener('keydown', leave)
    }
  }, [open, box])
}

export const Card = ({ className, children }: { className?: string; children: ReactNode }) => (
  <section className={cx('min-w-0 rounded-2xl border bg-panel p-5', className)}>{children}</section>
)

export const Empty = ({ children }: { children: ReactNode }) => (
  <p className="py-6 text-center text-sm text-muted">{children}</p>
)

export function Badge({ tone = 'plain', children }: { tone?: 'plain' | 'good' | 'bad'; children: ReactNode }) {
  const tones = { plain: 'bg-fill text-muted', good: 'bg-soft text-accent-strong', bad: 'bg-warn-soft text-warn' }
  return (
    <span className={cx('inline-block rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap', tones[tone])}>
      {children}
    </span>
  )
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm [&_td]:border-t [&_td]:py-2.5 [&_td]:pr-4 [&_td]:align-top [&_th]:pr-4 [&_th]:pb-2 [&_th]:font-medium [&_th]:whitespace-nowrap [&_th]:text-muted">
        <thead><tr>{head.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

export function Loaded<T>({ state, children }: { state: LoadState<T>; children: (data: T) => ReactNode }) {
  if (state.data) return <>{children(state.data)}</>
  if (state.error)
    return (
      <div className="flex flex-col items-center gap-3 py-10 text-sm">
        <p>{t('load_failed', { error: state.error })}</p>
        <Button onClick={state.reload}>{t('try_again')}</Button>
      </div>
    )
  return <p className="working py-10 text-center text-sm text-muted">{t('loading')}</p>
}

export interface LoadState<T> {
  data: T | null
  error: string | null
  reload: () => void
  set: (data: T) => void
}

/** Load when the page opens and whenever `key` changes. */
export function useLoad<T>(load: () => Promise<T>, key: string): LoadState<T> {
  const [state, setState] = useState<{ data: T | null; error: string | null }>({ data: null, error: null })
  const [round, setRound] = useState(0)
  useEffect(() => {
    let current = true
    load().then(
      (data) => current && setState({ data, error: null }),
      (e) => current && setState({ data: null, error: e.message }),
    )
    return () => {
      current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, round])
  return { ...state, reload: () => setRound((r) => r + 1), set: (data) => setState({ data, error: null }) }
}
