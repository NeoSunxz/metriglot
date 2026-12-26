import { CopyPlus, LayoutDashboard, MoreHorizontal, Pencil, Plus, Printer, RefreshCw, Share2, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Value } from '../api'
import { moment, t } from '../i18n'
import { go } from '../router'
import { Menu, MenuItem } from '../Sidebar'
import { Button, Card, Confirm, cx, failed, IconButton, Input, Loaded, Page, personName, toast, useLoad, useMe } from '../ui'
import { CardEditor } from './CardEditor'
import { ChartCard, type Edit } from './ChartCard'
import { FilterBar } from './FilterBar'
import type { CardResult, Dashboard, Item, Numbers, Settings } from './types'

const START: Settings = { period: 'last_30', compare: 'previous' }

export function DashboardPage({ id }: { id: string }) {
  const isNew = id === 'new'
  const empty = { id, title: '', author: '', shared: false, mine: true, updated_at: '', items: [], settings: START }
  const state = useLoad(() => (isNew ? Promise.resolve(empty) : api<Dashboard>('dashboard', { id })), id)
  if (state.data) return <Board key={state.data.updated_at} board={state.data} isNew={isNew} reload={state.reload} />
  return <Page title={t('dashboards')}><Loaded state={state}>{() => null}</Loaded></Page>
}

// Results are kept by query, so that moving or renaming a card loads nothing.
const keyOf = (item: Item) => JSON.stringify([item.request, item.view === 'number'])

function Board({ board, isNew, reload }: { board: Dashboard; isNew: boolean; reload: () => void }) {
  const me = useMe()
  const [settings, setSettings] = useState(board.settings)
  const [draft, setDraft] = useState<{ title: string; items: Item[] } | null>(isNew ? { title: '', items: [] } : null)
  const [editor, setEditor] = useState<number | 'new' | null>(null)
  const [removing, setRemoving] = useState(false)
  const [round, setRound] = useState(0)
  const [busy, setBusy] = useState(false)
  const dragged = useRef<number | null>(null)
  const items = draft?.items ?? board.items
  const { numbers, results, loading } = useNumbers(items, settings, round)
  const mayChange = board.mine || me.user!.role === 'admin'
  const changed = JSON.stringify(settings) !== JSON.stringify(board.settings)

  function pick(field: string, value: Value) {
    const filters = settings.filters ?? []
    const old = filters.find((f) => f.field === field)
    const off = old?.values?.length === 1 && old.values[0] === value
    const inBar = board.settings.filters?.some((f) => f.field === field)
    const entry = off ? { field } : { field, values: [value], picked: true }
    const rest = filters.filter((f) => f.field !== field)
    setSettings({
      ...settings,
      filters: old && (inBar || !off) ? filters.map((f) => (f === old ? entry : f)) : off ? rest : [...rest, entry],
    })
  }

  const save = async (body: object) => {
    setBusy(true)
    try {
      return await api<{ id: string }>('dashboard/save', body)
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }
  // What the bar shows while editing is what readers start with. Clicks in charts are not kept.
  const kept = { ...settings, filters: settings.filters?.map(({ field, values, picked }) => (picked || !values?.length ? { field } : { field, values })) }

  async function finish() {
    const title = draft!.title.trim()
    const saved = await save({ ...(isNew ? {} : { id: board.id }), title, shared: board.shared, items: draft!.items, settings: kept })
    if (!saved) return
    if (isNew) go(`dashboards/${saved.id}`, true)
    else reload()
  }

  async function duplicate() {
    const saved = await save({ title: t('copy_of', { title: board.title }).slice(0, 200), items: board.items, settings: kept })
    if (saved) (toast(t('copied_dashboard')), go(`dashboards/${saved.id}`))
  }

  const change = (items: Item[]) => setDraft({ ...draft!, items })
  const moved = (from: number, to: number) => {
    const order = [...items]
    const [card] = order.splice(from, 1)
    order.splice(to, 0, card!)
    change(order)
  }
  const editing = (i: number): Edit | undefined => draft ? {
    change: (c) => change(items.map((x, n) => (n === i ? { ...x, ...c } : x))),
    move: (by) => i + by >= 0 && i + by < items.length && moved(i, i + by),
    open: () => setEditor(i),
    copy: () => change([...items.slice(0, i + 1), { ...items[i]! }, ...items.slice(i + 1)]),
    remove: () => change(items.filter((_, n) => n !== i)),
    drag: {
      onDragStart: () => (dragged.current = i),
      onDragEnter: () => {
        if (dragged.current === null || dragged.current === i) return
        moved(dragged.current, i)
        dragged.current = i
      },
      onDragEnd: () => (dragged.current = null),
    },
  } : undefined

  const lead = isNew ? undefined : [
    board.author && t('by_author', { name: personName(board.author) }), t('updated', { at: moment(board.updated_at) }),
    board.shared && t('shared'),
  ].filter(Boolean).join(' · ')

  return (
    <Page
      wide
      title={draft ? t(isNew ? 'new_dashboard' : 'edit_dashboard') : board.title}
      lead={lead}
      actions={draft ? (
        <>
          <Button onClick={() => setEditor('new')} disabled={items.length >= 30}><Plus size={16} />{t('add_card')}</Button>
          <Button onClick={() => (isNew ? go('dashboards') : (setDraft(null), setSettings(board.settings)))}>{t('cancel')}</Button>
          <Button look="primary" disabled={busy || !draft.title.trim() || !items.length} onClick={finish}>{t('save')}</Button>
        </>
      ) : (
        <>
          <IconButton label={t('refresh')} className="size-10" onClick={() => setRound(round + 1)}><RefreshCw size={17} className={cx(loading && 'animate-spin')} /></IconButton>
          {mayChange
            ? <Button onClick={() => setDraft({ title: board.title, items: board.items })}><Pencil size={16} />{t('edit')}</Button>
            : <Button onClick={duplicate} disabled={busy}><CopyPlus size={16} />{t('make_mine')}</Button>}
          <Menu label={t('menu')} icon={<MoreHorizontal size={18} />}>
            <MenuItem icon={<Printer size={15} />} onClick={() => window.print()}>{t('print')}</MenuItem>
            {mayChange && (
              <>
                {me.user!.role !== 'guest' && (
                  <MenuItem icon={<Share2 size={15} />} onClick={() => void save({ id: board.id, title: board.title, items: board.items, settings: board.settings, shared: !board.shared }).then((ok) => ok && reload())}>
                    {t(board.shared ? 'unshare' : 'share')}
                  </MenuItem>
                )}
                <MenuItem icon={<CopyPlus size={15} />} onClick={duplicate}>{t('duplicate')}</MenuItem>
                <MenuItem icon={<Trash2 size={15} />} onClick={() => setRemoving(true)}>{t('remove')}</MenuItem>
              </>
            )}
          </Menu>
        </>
      )}
    >
      {draft && (
        <Input autoFocus={isNew} required maxLength={200} value={draft.title} placeholder={t('dashboard_name')} aria-label={t('dashboard_name')} onChange={(e) => setDraft({ ...draft, title: e.target.value })} className="max-w-xl text-base font-semibold" />
      )}
      <div className="@container flex flex-col gap-3">
        <FilterBar settings={settings} numbers={numbers} editing={!!draft} changed={changed} onChange={setSettings} onReset={() => setSettings(board.settings)} />
        {items.length ? (
          <div className={cx('grid grid-cols-2 gap-3 transition-opacity @2xl:grid-cols-6 @5xl:grid-cols-12', loading && numbers && 'opacity-60')}>
            {items.map((item, i) => (
              <ChartCard key={i} item={item} result={results.get(keyOf(item))} settings={settings} edit={editing(i)} onPick={pick} />
            ))}
          </div>
        ) : (
          <Card className="flex flex-col items-center gap-3 py-16 text-center">
            <LayoutDashboard size={28} className="text-muted" />
            <strong>{t('no_cards')}</strong>
            <p className="text-sm text-muted">{t('no_cards_lead')}</p>
            {draft && <Button look="primary" onClick={() => setEditor('new')}><Plus size={16} />{t('add_card')}</Button>}
          </Card>
        )}
      </div>
      {editor !== null && (
        <CardEditor
          item={editor === 'new' ? null : items[editor]!}
          onClose={() => setEditor(null)}
          onDone={(card) => (change(editor === 'new' ? [...items, card] : items.map((x, n) => (n === editor ? card : x))), setEditor(null))}
        />
      )}
      {removing && (
        <Confirm title={t('delete_dashboard')} action={t('remove')} onClose={() => setRemoving(false)} onConfirm={() => void api('dashboard/delete', { id: board.id }).then(() => go('dashboards'), failed)}>
          {t('delete_dashboard_lead')}
        </Confirm>
      )}
    </Page>
  )
}

/** Numbers for the cards. The old ones stay visible until the new ones arrive. */
function useNumbers(items: Item[], settings: Settings, round: number) {
  const wanted = useMemo(() => [...new Map(items.map((i) => [keyOf(i), i])).entries()], [items])
  const key = JSON.stringify([wanted.map(([k]) => k).sort(), settings, round])
  const [state, setState] = useState<{ numbers: Numbers | null; results: Map<string, CardResult>; key: string }>({ numbers: null, results: new Map(), key: '' })
  useEffect(() => {
    if (!wanted.length) return
    let current = true
    api<Numbers>('dashboard/run', { items: wanted.map(([, i]) => i), settings }).then(
      (numbers) => current && setState({ numbers, results: new Map(wanted.map(([k], i) => [k, numbers.results[i]!])), key }),
      (e) => current && (failed(e), setState((s) => ({ ...s, key }))),
    )
    return () => {
      current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return { ...state, loading: wanted.length > 0 && state.key !== key }
}
