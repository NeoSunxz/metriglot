import {
  Bell, BookOpen, ChevronLeft, FileText, LogIn, LogOut, KeyRound, LayoutDashboard, MoreHorizontal, Pencil, Pin,
  PinOff, Search, Settings2, SquarePen, Trash2, User, X,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ADMIN_PAGES } from './admin'
import { api, type Conversation } from './api'
import { changeConversation, deleteConversation, loadConversations, reset, useConversations } from './chat/threads'
import { language, LANGUAGES, setLanguage, t, type Key } from './i18n'
import { go } from './router'
import { setTheme, useTheme, type Theme } from './theme'
import { Button, Confirm, cx, failed, Field, IconButton, Input, Modal, toast, useDismiss, useMe } from './ui'

const LINK = 'flex min-h-9 items-center gap-2.5 rounded-lg px-3 text-sm transition-colors'

function NavLink({ to, on, icon, children }: { to: string; on: boolean; icon?: ReactNode; children: ReactNode }) {
  return (
    <a href={`#/${to}`} aria-current={on ? 'page' : undefined} className={cx(LINK, on ? 'bg-soft font-medium text-accent-strong' : 'hover:bg-soft')}>
      {icon}
      <span className="truncate">{children}</span>
    </a>
  )
}

export function Sidebar({ route, onNavigate }: { route: string[]; onNavigate: () => void }) {
  const me = useMe()
  const [page = '', id = ''] = route
  const inAdmin = page === 'admin'
  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <div className="flex items-center gap-2.5 px-2 pt-1">
        <img src="/icon.svg" alt="" className="size-7" />
        <span className="min-w-0 flex-1 truncate text-[17px] font-bold">Metriglot</span>
        <News />
        <IconButton label={t('close')} className="md:hidden" onClick={onNavigate}><X size={18} /></IconButton>
      </div>
      {inAdmin ? (
        <nav className="flex flex-1 flex-col gap-1 overflow-y-auto">
          <a href="#/" className={cx(LINK, 'mb-2 text-muted hover:bg-soft hover:text-ink')}><ChevronLeft size={16} />{t('back_to_app')}</a>
          {ADMIN_PAGES.map(({ path, label, icon: Icon }) => (
            <NavLink key={path} to={`admin/${path}`} on={(id || 'overview') === path} icon={<Icon size={16} />}>{t(label)}</NavLink>
          ))}
        </nav>
      ) : (
        <>
          <nav className="flex flex-col gap-0.5">
            <a href="#/" onClick={onNavigate} aria-current={page === '' ? 'page' : undefined} className={cx(LINK, 'font-semibold', page === '' ? 'bg-soft text-accent-strong' : 'hover:bg-soft')}>
              <SquarePen size={16} />{t('new_chat')}
            </a>
            <NavLink to="dashboards" on={page === 'dashboards'} icon={<LayoutDashboard size={16} />}>{t('dashboards')}</NavLink>
            <NavLink to="reports" on={page === 'reports'} icon={<FileText size={16} />}>{t('reports')}</NavLink>
            <NavLink to="dictionary" on={page === 'dictionary'} icon={<BookOpen size={16} />}>{t('dictionary')}</NavLink>
          </nav>
          <Conversations current={page === 'c' ? id : ''} />
        </>
      )}
      <div className="flex flex-col gap-0.5 border-t pt-2">
        {me.user!.role === 'admin' ? (
          !inAdmin && <NavLink to="admin/overview" on={false} icon={<Settings2 size={16} />}>{t('admin')}</NavLink>
        ) : (
          me.demo && <NavLink to="model" on={page === 'model'} icon={<Settings2 size={16} />}>{t('nav_model')}</NavLink>
        )}
        <Account />
      </div>
    </div>
  )
}

/** Answers that are being written, or were finished while nobody looked. */
function News() {
  const all = useConversations() ?? []
  const items = [...all.filter((c) => c.unread), ...all.filter((c) => c.running)]
  const unread = all.some((c) => c.unread)
  return (
    <Menu
      label={t(unread ? 'news_unread' : 'news')}
      icon={<span className="relative"><Bell size={17} />{unread && <Dot className="absolute -top-0.5 -right-0.5" />}</span>}
    >
      <div className="flex w-56 flex-col">
        {!items.length && <p className="px-3 py-2 text-[13px] text-muted">{t('no_news')}</p>}
        {items.map((c) => (
          <button key={c.id} type="button" onClick={() => go(`c/${c.id}`)} className="flex flex-col gap-0.5 rounded-lg px-3 py-2 text-left text-sm hover:bg-soft">
            <span className="line-clamp-2 wrap-anywhere">{c.title}</span>
            <span className={cx('text-xs', c.running ? 'working text-muted' : 'text-accent')}>{t(c.running ? 'news_running' : 'news_done')}</span>
          </button>
        ))}
      </div>
    </Menu>
  )
}

const Dot = ({ className }: { className?: string }) => <span className={cx('size-2 shrink-0 rounded-full bg-accent', className)} />

function Conversations({ current }: { current: string }) {
  const all = useConversations()
  const [filter, setFilter] = useState('')
  useEffect(() => {
    if (!all) loadConversations().catch(failed)
  }, [all])
  const shown = (all ?? []).filter((c) => c.title.toLowerCase().includes(filter.trim().toLowerCase()))
  const groups = new Map<Key, Conversation[]>()
  const midnight = new Date().setHours(0, 0, 0, 0)
  for (const c of shown) {
    const at = new Date(c.updated_at).getTime()
    const key = c.pinned ? 'pinned' : at >= midnight ? 'group_today' : at >= midnight - 6 * 86_400_000 ? 'group_week' : 'group_older'
    groups.set(key, [...(groups.get(key) ?? []), c])
  }
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      {(all?.length ?? 0) > 5 && (
        <div className="relative">
          <Search size={15} className="absolute top-2.5 left-3 text-muted" />
          <Input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t('search_chats')} aria-label={t('search_chats')} className="min-h-9 pl-9" />
        </div>
      )}
      <nav aria-label={t('search_chats')} className="min-h-0 flex-1 overflow-y-auto">
        {all && !shown.length && <p className="px-3 py-2 text-[13px] text-muted">{t(filter ? 'no_match' : 'no_chats')}</p>}
        {[...groups].map(([key, items]) => (
          <div key={key} className="mb-3">
            <div className="px-3 pb-1 text-xs text-muted">{t(key)}</div>
            {items.map((c) => <Entry key={c.id} item={c} on={c.id === current} />)}
          </div>
        ))}
      </nav>
    </div>
  )
}

function Entry({ item, on }: { item: Conversation; on: boolean }) {
  const [dialog, setDialog] = useState<'rename' | 'delete' | null>(null)
  const [title, setTitle] = useState(item.title)
  const change = (c: Parameters<typeof changeConversation>[1]) => changeConversation(item.id, c).catch(failed)
  return (
    <div className={cx('group flex items-center rounded-lg', on ? 'bg-soft' : 'hover:bg-soft')}>
      <a href={`#/c/${item.id}`} aria-current={on ? 'page' : undefined} title={item.title} className={cx('min-w-0 flex-1 truncate py-2 pl-3 text-sm', on && 'font-medium text-accent-strong')}>
        {item.title}
      </a>
      {item.running ? <span title={t('news_running')} className="working mr-1 size-2 shrink-0 rounded-full border-2 border-accent" /> : item.unread && <Dot className="mr-1" />}
      <Menu label={t('menu')} icon={<MoreHorizontal size={16} />} className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 has-[[aria-expanded=true]]:opacity-100 max-md:opacity-100">
        <MenuItem icon={item.pinned ? <PinOff size={15} /> : <Pin size={15} />} onClick={() => change({ pinned: !item.pinned })}>{t(item.pinned ? 'unpin' : 'pin')}</MenuItem>
        <MenuItem icon={<Pencil size={15} />} onClick={() => (setTitle(item.title), setDialog('rename'))}>{t('rename')}</MenuItem>
        <MenuItem icon={<Trash2 size={15} />} onClick={() => setDialog('delete')}>{t('remove')}</MenuItem>
      </Menu>
      {dialog === 'rename' && (
        <Modal title={t('rename')} onClose={() => setDialog(null)}>
          <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void change({ title: title.trim() }), setDialog(null))}>
            <Input autoFocus required maxLength={200} value={title} aria-label={t('rename')} onChange={(e) => setTitle(e.target.value)} />
            <div className="flex justify-end"><Button look="primary" type="submit" disabled={!title.trim()}>{t('save')}</Button></div>
          </form>
        </Modal>
      )}
      {dialog === 'delete' && (
        <Confirm title={t('delete_chat')} action={t('remove')} onClose={() => setDialog(null)} onConfirm={() => (on && go(''), deleteConversation(item.id).catch(failed))}>
          {t('delete_chat_lead')}
        </Confirm>
      )}
    </div>
  )
}

export function Menu({ label, icon, up, wide, className, children }: {
  label: string; icon: ReactNode; up?: boolean; wide?: boolean; className?: string; children: ReactNode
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
          className={cx('absolute right-0 z-30 flex min-w-44 flex-col rounded-xl border bg-panel p-1 shadow-lg', up ? 'bottom-full mb-1' : 'top-full', wide && 'left-0')}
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

function Account() {
  const me = useMe()
  const theme = useTheme()
  const [password, setPassword] = useState(false)
  const user = me.user!
  const role = t(user.role === 'admin' ? 'administrator' : user.role === 'member' ? 'member' : 'visitor')
  const select = 'h-8 min-w-0 flex-1 rounded-lg border bg-panel px-2 text-[13px]'
  return (
    <div>
      <Menu
        wide
        up
        label={t('menu')}
        icon={
          <>
            <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent-strong text-on-accent"><User size={16} /></span>
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{user.name || role}</span>
              {user.name && <span className="block text-xs text-muted">{role}</span>}
            </span>
            <MoreHorizontal size={16} className="text-muted" />
          </>
        }
      >
        <label className="flex items-center gap-2 px-3 py-1.5 text-[13px]">
          <span className="w-16 text-muted">{t('language')}</span>
          <select value={language()} onChange={(e) => setLanguage(e.target.value)} className={select}>
            {Object.entries(LANGUAGES).map(([code, l]) => <option key={code} value={code}>{l.name}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 px-3 py-1.5 text-[13px]">
          <span className="w-16 text-muted">{t('theme')}</span>
          <select value={theme.choice} onChange={(e) => setTheme(e.target.value as Theme)} className={select}>
            {(['auto', 'light', 'dark'] as const).map((x) => <option key={x} value={x}>{t(`theme_${x}`)}</option>)}
          </select>
        </label>
        {me.own_password && <MenuItem icon={<KeyRound size={15} />} onClick={() => setPassword(true)}>{t('change_password')}</MenuItem>}
        {user.role === 'guest'
          ? me.can_sign_in && <MenuItem icon={<LogIn size={15} />} onClick={() => go('login')}>{t('sign_in')}</MenuItem>
          : <MenuItem icon={<LogOut size={15} />} onClick={signOut}>{t('sign_out')}</MenuItem>}
      </Menu>
      {password && <PasswordDialog onClose={() => setPassword(false)} />}
    </div>
  )
}

async function signOut() {
  await api('logout', {}).catch(failed)
  reset()
  go('')
  window.dispatchEvent(new Event('signed-out'))
}

function PasswordDialog({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  return (
    <Modal title={t('change_password')} onClose={onClose}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          api('password', { current, new: next }).then(() => (toast(t('password_changed')), onClose()), failed)
        }}
      >
        <Field label={t('current_password')}><Input type="password" required autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
        <Field label={t('new_password')} hint={t('password_hint')}><Input type="password" required minLength={8} autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} /></Field>
        <div className="flex justify-end"><Button look="primary" type="submit">{t('save')}</Button></div>
      </form>
    </Modal>
  )
}
