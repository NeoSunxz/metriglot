import { Menu as MenuIcon } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { AdminPage, ModelPage } from './admin'
import { api, type Me } from './api'
import { ChatPage } from './chat/ChatPage'
import { reset, useConversations } from './chat/threads'
import { t, useLanguage } from './i18n'
import { DictionaryPage } from './pages/Dictionary'
import { LoginPage } from './pages/Login'
import { DashboardPage } from './dashboards/DashboardPage'
import { DashboardsPage } from './dashboards/DashboardsPage'
import { PublicReport } from './reports/PublicReport'
import { ReportPage } from './reports/ReportPage'
import { ReportsPage } from './reports/ReportsPage'
import { useRoute } from './router'
import { Sidebar } from './Sidebar'
import { Button, cx, IconButton, MeContext, Toasts } from './ui'

export function App() {
  const lang = useLanguage()
  const route = useRoute()
  const [me, setMe] = useState<Me | null>(null)
  const [error, setError] = useState('')
  const news = useConversations()?.filter((c) => c.unread).length
  const load = useCallback(() => {
    setError('')
    api<Me>('me').then(setMe, (e) => setError(e.message))
  }, [])

  // Labels of measures come in the chosen language, too.
  const open = route[0] === 's' // a report for people without an account
  useEffect(() => void (open || load()), [load, lang, open])
  useEffect(() => {
    window.addEventListener('signed-out', load)
    return () => window.removeEventListener('signed-out', load)
  }, [load])
  useEffect(() => {
    document.documentElement.lang = lang
    document.title = `${news ? `(${news}) ` : ''}${me?.label ? `${me.label} – ` : ''}Metriglot`
  }, [lang, me, news])

  let content = <p className="working p-10 text-center text-sm text-muted">{t('loading')}</p>
  if (open) content = <PublicReport key={lang} token={route[1] ?? ''} />
  else if (error)
    content = (
      <div className="flex flex-col items-center gap-3 p-10 text-sm">
        <p>{t('load_failed', { error })}</p>
        <Button onClick={load}>{t('try_again')}</Button>
      </div>
    )
  else if (me && (!me.user || route[0] === 'login'))
    content = <LoginPage me={me} onDone={() => (reset(), load())} />
  else if (me)
    content = (
      <MeContext value={me}>
        <Shell key={lang} route={route} onChanged={load} />
      </MeContext>
    )
  return (
    <>
      {content}
      <Toasts />
    </>
  )
}

function Shell({ route, onChanged }: { route: string[]; onChanged: () => void }) {
  const [menu, setMenu] = useState(false)
  const address = route.join('/')
  useEffect(() => setMenu(false), [address])
  const [page = '', id = ''] = route
  return (
    <div className="flex h-dvh">
      {menu && <div className="fixed inset-0 z-30 bg-black/40 md:hidden" onClick={() => setMenu(false)} />}
      <aside
        className={cx(
          'no-print fixed inset-y-0 left-0 z-40 w-72 border-r bg-side transition-[transform,visibility] md:static md:visible md:w-64 md:shrink-0 md:translate-x-0',
          !menu && 'invisible -translate-x-full',
        )}
      >
        <Sidebar route={route} onNavigate={() => setMenu(false)} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="no-print flex items-center gap-2 border-b bg-panel px-2 py-1.5 md:hidden">
          <IconButton label={t('menu')} className="size-10" onClick={() => setMenu(true)}><MenuIcon size={20} /></IconButton>
          <img src="/icon.svg" alt="" className="size-6" />
          <span className="font-semibold">Metriglot</span>
        </div>
        <main className="min-h-0 flex-1">
          {page === 'dashboards' ? (id ? <DashboardPage key={id} id={id} /> : <DashboardsPage />)
            : page === 'reports' ? (id ? <ReportPage key={id} id={id} mode={route[2]} /> : <ReportsPage />)
            : page === 'dictionary' ? <DictionaryPage />
            : page === 'admin' ? <AdminPage page={id || 'overview'} onChanged={onChanged} />
            : page === 'model' ? <ModelPage />
            : <ChatPage key={page === 'c' ? 'chat' : address} id={page === 'c' ? id : ''} prefill={page === 'ask' ? decodeURIComponent(id) : undefined} />}
        </main>
      </div>
    </div>
  )
}
