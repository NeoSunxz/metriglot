import { Activity, Database, MessageSquareWarning, Plug, ScrollText, SlidersHorizontal, Users } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { t, type Key } from '../i18n'
import { Empty, useMe } from '../ui'
import { ConnectPage } from './Connect'
import { FeedbackPage, LogPage } from './Lists'
import { OverviewPage } from './Overview'
import { SettingsPage } from './Settings'
import { UsersPage } from './Users'

export const ADMIN_PAGES = [
  {
    group: 'group_usage',
    pages: [
      { path: 'overview', label: 'nav_overview', icon: Activity },
      { path: 'feedback', label: 'nav_feedback', icon: MessageSquareWarning },
      { path: 'log', label: 'nav_log', icon: ScrollText },
    ],
  },
  { group: 'group_data', pages: [{ path: 'model', label: 'nav_model', icon: Database }] },
  { group: 'group_people', pages: [{ path: 'users', label: 'nav_users', icon: Users }] },
  {
    group: 'group_system',
    pages: [
      { path: 'settings', label: 'nav_settings', icon: SlidersHorizontal },
      { path: 'connect', label: 'nav_connect', icon: Plug },
    ],
  },
] satisfies { group: Key; pages: { path: string; label: Key; icon: unknown }[] }[]

export function AdminPage({ page, onChanged }: { page: string; onChanged: () => void }) {
  if (useMe().user!.role !== 'admin') return <Empty>403</Empty>
  switch (page) {
    case 'model': return <ModelPage onChanged={onChanged} />
    case 'users': return <UsersPage />
    case 'settings': return <SettingsPage onChanged={onChanged} />
    case 'feedback': return <FeedbackPage />
    case 'log': return <LogPage />
    case 'connect': return <ConnectPage />
    default: return <OverviewPage />
  }
}

/** The model builder is a page of its own. Leaving it may mean that measures have changed. */
export function ModelPage({ onChanged }: { onChanged?: () => void }) {
  const changed = useRef(onChanged)
  useEffect(() => {
    const leave = changed.current
    return () => leave?.()
  }, [])
  return <iframe src="/model/" title={t('nav_model')} className="block h-full w-full border-0 bg-ground" />
}
