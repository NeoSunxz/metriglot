import { Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { moment, t } from '../i18n'
import { Badge, Button, Card, Empty, failed, Field, Input, Loaded, Modal, Page, Select, Table, toast, useLoad } from '../ui'

interface Person {
  id?: number
  username: string
  name: string
  role: 'admin' | 'member'
  login: string
  active: boolean
  seen_at?: string | null
}
interface Data {
  users: Person[]
  logins: string[]
}

export function UsersPage() {
  const state = useLoad(() => api<Data>('admin/users'), '')
  const [editing, setEditing] = useState<Person | null>(null)
  const logins = state.data?.logins ?? []
  return (
    <Page
      title={t('nav_users')}
      lead={t('users_lead')}
      actions={
        <Button look="primary" disabled={!state.data} onClick={() => setEditing({ username: '', name: '', role: 'member', login: logins[0] ?? '', active: true })}>
          <Plus size={16} />{t('add_user')}
        </Button>
      }
    >
      <Card>
        <Loaded state={state}>
          {({ users }) => users.length ? (
            <Table head={[t('name'), t('role'), t('login'), t('last_seen'), '']}>
              {users.map((u) => (
                <tr key={u.id}>
                  <td><div className="font-medium">{u.name}</div><div className="text-[13px] text-muted">{u.username}</div></td>
                  <td><Badge tone={u.role === 'admin' ? 'good' : 'plain'}>{t(u.role === 'admin' ? 'administrator' : 'member')}</Badge>{!u.active && <> <Badge tone="bad">{t('inactive')}</Badge></>}</td>
                  <td>{u.login}</td>
                  <td className="whitespace-nowrap">{u.seen_at ? moment(u.seen_at) : t('never')}</td>
                  <td className="text-right"><Button small onClick={() => setEditing(u)}>{t('edit')}</Button></td>
                </tr>
              ))}
            </Table>
          ) : <Empty>{t('no_users')}</Empty>}
        </Loaded>
      </Card>
      {editing && <Editor person={editing} logins={logins} onClose={() => setEditing(null)} onSaved={state.set} />}
    </Page>
  )
}

function Editor({ person, logins, onClose, onSaved }: {
  person: Person; logins: string[]; onClose: () => void; onSaved: (d: Data) => void
}) {
  const [p, setP] = useState(person)
  const [password, setPassword] = useState('')
  const set = (change: Partial<Person>) => setP({ ...p, ...change })
  async function save() {
    const { id, username, name, role, login, active } = p
    try {
      onSaved(await api<Data>('admin/user/save', { id, username, name, role, login, active, password: password || undefined }))
      toast(t('saved'))
      onClose()
    } catch (e) {
      failed(e)
    }
  }
  return (
    <Modal title={t(p.id ? 'edit_user' : 'add_user')} onClose={onClose}>
      <form className="flex flex-col gap-4" onSubmit={(e) => (e.preventDefault(), void save())}>
        <Field label={t('name')}><Input required maxLength={80} value={p.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label={t('username')}><Input required minLength={2} maxLength={80} pattern="[A-Za-z0-9._@+\-]+" autoComplete="off" autoCapitalize="none" value={p.username} onChange={(e) => set({ username: e.target.value })} /></Field>
        <Field label={t('password')} hint={t(p.id ? 'keep_password' : 'password_hint')}><Input type="password" required={!p.id} minLength={8} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label={t('role')}>
            <Select value={p.role} onChange={(e) => set({ role: e.target.value as Person['role'] })}>
              <option value="member">{t('member')}</option>
              <option value="admin">{t('administrator')}</option>
            </Select>
          </Field>
          <Field label={t('login')} hint={t('login_hint')}>
            <Select value={p.login} onChange={(e) => set({ login: e.target.value })}>{logins.map((l) => <option key={l}>{l}</option>)}</Select>
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-(--accent)" checked={p.active} onChange={(e) => set({ active: e.target.checked })} />{t('active')}</label>
        <div className="flex justify-end gap-2"><Button onClick={onClose}>{t('cancel')}</Button><Button look="primary" type="submit">{t('save')}</Button></div>
      </form>
    </Modal>
  )
}
