import { useState } from 'react'
import { api, type Me } from '../api'
import { t } from '../i18n'
import { go } from '../router'
import { Button, Field, Input } from '../ui'

export function LoginPage({ me, onDone }: { me: Me; onDone: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit() {
    setBusy(true)
    setError('')
    try {
      await api('login', { username, password })
      go('', true)
      onDone()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="flex w-full max-w-sm flex-col gap-6 rounded-2xl border bg-panel p-7">
        <div className="flex flex-col items-center gap-3 text-center">
          <img src="/icon.svg" alt="" className="size-12" />
          <h1 className="text-xl font-semibold">Metriglot</h1>
          <p className="text-sm text-muted">{t('sign_in_lead')}</p>
        </div>
        <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void submit())}>
          <Field label={t('username')}>
            <Input id="username" autoFocus required autoComplete="username" autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} />
          </Field>
          <Field label={t('password')}>
            <Input id="password" type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          {error && <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{error}</p>}
          <Button look="primary" type="submit" disabled={busy}>{t('sign_in')}</Button>
          {me.demo && <Button look="quiet" onClick={() => go('')}>{t('as_visitor')}</Button>}
        </form>
      </div>
    </main>
  )
}
