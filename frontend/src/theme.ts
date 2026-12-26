import { useSyncExternalStore } from 'react'
import { remember } from './i18n'

export type Theme = 'auto' | 'light' | 'dark'
const system = window.matchMedia('(prefers-color-scheme: dark)')
const listeners = new Set<() => void>()
let printing = false
let state = compute((remember('metriglot-theme') as Theme) ?? 'auto')

function compute(choice: Theme) {
  const dark = !printing && (choice === 'dark' || (choice === 'auto' && system.matches))
  document.documentElement.classList.toggle('dark', dark)
  return { choice, dark, printing }
}

function update(choice: Theme) {
  state = compute(choice)
  listeners.forEach((l) => l())
}

system.addEventListener('change', () => update(state.choice))
// Paper is white, whatever the screen shows.
const print = (on: boolean) => () => {
  printing = on
  update(state.choice)
}
window.addEventListener('beforeprint', print(true))
window.addEventListener('afterprint', print(false))

export function setTheme(choice: Theme) {
  remember('metriglot-theme', choice)
  update(choice)
}

export const useTheme = () =>
  useSyncExternalStore((l) => (listeners.add(l), () => void listeners.delete(l)), () => state)
