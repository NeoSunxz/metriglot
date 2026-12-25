import { useSyncExternalStore } from 'react'
import { en } from './texts/en'
import { zh } from './texts/zh'

export type Key = keyof typeof en
export const LANGUAGES: Record<string, { name: string; texts: Record<Key, string> }> = {
  en: { name: 'English', texts: en },
  'zh-CN': { name: '简体中文', texts: zh },
}

const STORED = 'metriglot-lang' // also read by the model builder
const listeners = new Set<() => void>()
let current = start()

function start(): string {
  const wanted = [remember(STORED), ...navigator.languages].filter(Boolean) as string[]
  for (const w of wanted) {
    const base = w.toLowerCase().split('-')[0]
    const found = Object.keys(LANGUAGES).find((l) => l.toLowerCase().split('-')[0] === base)
    if (found) return found
  }
  return 'en'
}

/** Read or store something in this browser. Storage may be unavailable. */
export function remember(key: string, value?: string): string | null {
  try {
    if (value !== undefined) localStorage.setItem(key, value)
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

export const language = () => current

export function setLanguage(value: string) {
  current = value
  remember(STORED, value)
  document.documentElement.lang = value
  for (const l of listeners) l()
}

export function useLanguage(): string {
  return useSyncExternalStore((l) => (listeners.add(l), () => listeners.delete(l)), language)
}

export function t(key: Key, values: Record<string, string | number> = {}): string {
  return LANGUAGES[current]!.texts[key].replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ''))
}

export function moment(value: string | null | undefined): string {
  if (!value) return '–'
  const options: Intl.DateTimeFormatOptions = { dateStyle: 'medium', timeStyle: 'short' }
  return new Intl.DateTimeFormat(current, options).format(new Date(value))
}

export const count = (n: number) =>
  new Intl.NumberFormat(current, n >= 10_000 ? { notation: 'compact', maximumFractionDigits: 1 } : {}).format(n)
