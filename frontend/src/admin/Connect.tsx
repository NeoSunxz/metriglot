import { Copy } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { moment, t } from '../i18n'
import { Button, Card, Confirm, copyText, failed, Field, IconButton, Input, Loaded, Page, Select, Table, useLoad, useMe } from '../ui'

interface Key {
  id: number
  name: string
  login: string
  created_at: string
  used_at: string | null
}

export function ConnectPage() {
  const me = useMe()
  const state = useLoad(() => api<{ keys: Key[] }>('keys'), '')
  const [name, setName] = useState('')
  const [login, setLogin] = useState(me.logins[0] ?? '')
  const [secret, setSecret] = useState('')
  const [revoking, setRevoking] = useState<Key | null>(null)

  async function change(path: string, body: object) {
    try {
      const data = await api<{ keys: Key[]; key?: string }>(path, body)
      state.set(data)
      setSecret(data.key ?? '')
      setName('')
    } catch (e) {
      failed(e)
    }
  }
  const url = `${window.location.origin}/mcp`
  const key = secret || (me.open_to_agents ? '' : t('your_key'))
  const command = `claude mcp add --transport http metriglot ${url}${key ? ` --header "Authorization: Bearer ${key}"` : ''}`
  const config = { mcpServers: { metriglot: { type: 'http', url, ...(key && { headers: { Authorization: `Bearer ${key}` } }) } } }

  return (
    <Page title={t('nav_connect')} lead={t('connect_lead')}>
      <Card className="flex flex-col gap-4">
        <div>
          <h2 className="font-semibold">{t('access_keys')}</h2>
          <p className="text-[13px] text-muted">{t(me.open_to_agents ? 'keys_optional' : 'keys_required')}</p>
        </div>
        {secret && (
          <div className="flex flex-col gap-2 rounded-xl bg-soft p-4 text-sm">
            <strong>{t('key_once')}</strong>
            <Code>{secret}</Code>
          </div>
        )}
        <Loaded state={state}>
          {({ keys }) => keys.length > 0 && (
            <Table head={[t('key_name'), t('login'), t('created'), t('last_used'), '']}>
              {keys.map((k) => (
                <tr key={k.id}>
                  <td className="font-medium">{k.name}</td>
                  <td>{k.login}</td>
                  <td className="whitespace-nowrap">{moment(k.created_at)}</td>
                  <td className="whitespace-nowrap">{k.used_at ? moment(k.used_at) : t('never')}</td>
                  <td className="text-right"><Button small onClick={() => setRevoking(k)}>{t('revoke')}</Button></td>
                </tr>
              ))}
            </Table>
          )}
        </Loaded>
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => (e.preventDefault(), void change('key/create', { name: name.trim(), login }))}>
          <div className="min-w-48 flex-1"><Field label={t('key_name')}><Input required maxLength={60} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} /></Field></div>
          <div className="min-w-48 flex-1"><Field label={t('login')}><Select value={login} onChange={(e) => setLogin(e.target.value)}>{me.logins.map((l) => <option key={l}>{l}</option>)}</Select></Field></div>
          <Button look="primary" type="submit" disabled={!name.trim()}>{t('create_key')}</Button>
        </form>
      </Card>
      <Card className="flex flex-col gap-3 text-sm">
        <h2 className="text-base font-semibold">{t('mcp_address')}</h2>
        <Code>{url}</Code>
        <h2 className="text-base font-semibold">Claude Code</h2>
        <Code>{command}</Code>
        <h2 className="text-base font-semibold">{t('other_agents')}</h2>
        <Code>{JSON.stringify(config, null, 2)}</Code>
      </Card>
      {revoking && (
        <Confirm title={t('revoke_title', { name: revoking.name })} action={t('revoke')} onClose={() => setRevoking(null)} onConfirm={() => void change('key/delete', { id: revoking.id })}>
          {t('revoke_lead')}
        </Confirm>
      )}
    </Page>
  )
}

function Code({ children }: { children: string }) {
  return (
    <div className="flex items-start gap-1 rounded-xl bg-ground p-1.5">
      <pre className="min-w-0 flex-1 overflow-x-auto p-1.5 font-mono text-[13px]">{children}</pre>
      <IconButton label={t('copy')} onClick={() => copyText(children)}><Copy size={15} /></IconButton>
    </div>
  )
}
