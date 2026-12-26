import { ArrowUp, Paperclip, Square, Star } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { t } from '../i18n'
import { Menu } from '../Menu'
import { ModelOptions } from '../ModelOptions'
import { useMe } from '../ui'
import { ACCEPTED, pasted, type useAttachments } from './attach'
import { useFavorites } from './favorites'
import { Files } from './Files'

export interface Options {
  model: string
  login: string
}

export function Composer({ text, setText, running, stopping, attachments, options, setOptions, onSend, onStop }: {
  text: string
  setText: (v: string) => void
  running: boolean
  stopping?: boolean
  attachments: ReturnType<typeof useAttachments>
  options: Options
  setOptions: (o: Options) => void
  onSend: () => void
  onStop: () => void
}) {
  const me = useMe()
  const box = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const el = box.current!
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])
  const picker = useRef<HTMLInputElement>(null)
  const favorites = useFavorites()
  const { files, loading, add, remove } = attachments
  const blind = files.some((f) => f.type === 'image') && !me.ai?.models.find((m) => m.id === options.model)?.images
  const ready = !running && !!text.trim() && !loading && !blind
  const small = 'h-8 max-w-44 truncate rounded-lg bg-transparent px-1.5 text-[13px] text-muted hover:bg-soft hover:text-ink'

  return (
    <form
      onSubmit={(e) => (e.preventDefault(), ready && onSend())}
      onDragOver={(e) => me.can_attach && e.preventDefault()}
      onDrop={(e) => {
        if (!me.can_attach || !e.dataTransfer.files.length) return
        e.preventDefault()
        void add([...e.dataTransfer.files])
      }}
      className="flex flex-col gap-1.5 rounded-[26px] border bg-panel p-3 shadow-sm focus-within:border-accent"
    >
      <Files files={files} loading={loading} onRemove={remove} />
      {blind && <p className="px-2 text-[13px] text-warn">{t('model_blind')}</p>}
      <textarea
        ref={box}
        id="question"
        rows={1}
        maxLength={4000}
        value={text}
        placeholder={t('your_question')}
        aria-label={t('your_question')}
        title={t('send_hint')}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          // Enter also confirms words in Chinese and Japanese input methods.
          if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
          e.preventDefault()
          if (ready) onSend()
        }}
        onPaste={(e) => {
          const found = me.can_attach ? pasted(e.clipboardData) : []
          if (!found.length) return
          e.preventDefault()
          void add(found)
        }}
        className="w-full resize-none bg-transparent px-2 py-1.5 placeholder:text-muted focus:outline-none"
      />
      <div className="flex items-center gap-1">
        {me.can_attach && (
          <>
            <input ref={picker} type="file" multiple hidden accept={ACCEPTED} onChange={(e) => (void add([...(e.target.files ?? [])]), (e.target.value = ''))} />
            <button type="button" title={t('attach_hint')} onClick={() => picker.current!.click()} className="flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2 text-[13px] text-muted hover:bg-soft hover:text-ink">
              <Paperclip size={16} /><span className="max-sm:sr-only">{t('attach')}</span>
            </button>
          </>
        )}
        {favorites.length > 0 && (
          <Menu up start label={t('favorites')} icon={<Star size={16} />}>
            <div className="flex max-h-72 w-72 flex-col overflow-y-auto">
              {favorites.map((f) => (
                <button key={f.id} type="button" onClick={() => (setText(f.text), box.current!.focus())} className="rounded-lg px-3 py-2 text-left text-sm wrap-anywhere hover:bg-soft">{f.text}</button>
              ))}
            </div>
          </Menu>
        )}
        <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-1">
          {me.ai && me.ai.models.length > 1 && (
            <select aria-label={t('ai_model')} title={t('ai_model')} value={options.model} onChange={(e) => setOptions({ ...options, model: e.target.value })} className={small}>
              <ModelOptions models={me.ai.models} />
            </select>
          )}
          {me.logins.length > 1 && (
            <select aria-label={t('see_as')} title={t('see_as')} value={options.login} onChange={(e) => setOptions({ ...options, login: e.target.value })} className={small}>
              {me.logins.map((l) => <option key={l} value={l}>{t('see_as')}: {l}</option>)}
            </select>
          )}
        </div>
        {running ? (
          <button type="button" id="stop" aria-label={t('stop')} title={t('stop')} disabled={stopping} onClick={onStop} className="flex size-10 shrink-0 items-center justify-center rounded-full disabled:opacity-35 bg-ink text-panel">
            <Square size={14} fill="currentColor" />
          </button>
        ) : (
          <button id="send" aria-label={t('send')} title={t('send')} disabled={!ready} className="flex size-10 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent disabled:opacity-35">
            <ArrowUp size={18} />
          </button>
        )}
      </div>
    </form>
  )
}
