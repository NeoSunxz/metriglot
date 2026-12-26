import { ArrowUp, Square } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { t } from '../i18n'
import { ModelOptions } from '../ModelOptions'
import { useMe } from '../ui'

export interface Options {
  model: string
  login: string
}

export function Composer({ text, setText, running, stopping, options, setOptions, onSend, onStop }: {
  text: string
  setText: (v: string) => void
  running: boolean
  stopping?: boolean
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
  const small = 'h-8 max-w-44 truncate rounded-lg bg-transparent px-1.5 text-[13px] text-muted hover:bg-soft hover:text-ink'

  return (
    <form
      onSubmit={(e) => (e.preventDefault(), !running && text.trim() && onSend())}
      className="flex flex-col gap-1.5 rounded-[26px] border bg-panel p-3 shadow-sm focus-within:border-accent"
    >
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
          if (!running && text.trim()) onSend()
        }}
        className="w-full resize-none bg-transparent px-2 py-1.5 placeholder:text-muted focus:outline-none"
      />
      <div className="flex items-center gap-2">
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
          <button id="send" aria-label={t('send')} title={t('send')} disabled={!text.trim()} className="flex size-10 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent disabled:opacity-35">
            <ArrowUp size={18} />
          </button>
        )}
      </div>
    </form>
  )
}
