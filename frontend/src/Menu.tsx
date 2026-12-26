import { useRef, useState, type ReactNode } from 'react'
import { cx, IconButton, useDismiss } from './ui'

export const LINK = 'flex min-h-9 items-center gap-2.5 rounded-lg px-3 text-sm transition-colors'

export function Menu({ label, icon, up, start, wide, className, children }: {
  label: string; icon: ReactNode; up?: boolean; start?: boolean; wide?: boolean; className?: string; children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useDismiss(open, box, () => setOpen(false))
  return (
    <div ref={box} className={cx('relative', wide && 'w-full', className)}>
      {wide ? (
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={cx(LINK, 'w-full py-1.5 text-left hover:bg-soft')}>{icon}</button>
      ) : (
        <IconButton label={label} aria-expanded={open} onClick={() => setOpen(!open)}>{icon}</IconButton>
      )}
      {open && (
        <div
          onClick={(e) => (e.target as HTMLElement).closest('button') && setOpen(false)}
          className={cx('absolute z-30 flex min-w-44 flex-col rounded-xl border bg-panel p-1 shadow-lg', up ? 'bottom-full mb-1' : 'top-full', wide ? 'inset-x-0' : start ? 'left-0' : 'right-0')}
        >
          {children}
        </div>
      )}
    </div>
  )
}

export const MenuItem = ({ icon, onClick, children }: { icon: ReactNode; onClick: () => void; children: ReactNode }) => (
  <button type="button" onClick={onClick} className={cx(LINK, 'text-left hover:bg-soft')}>{icon}{children}</button>
)
