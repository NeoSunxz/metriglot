import { useEffect, useSyncExternalStore } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { failed, toast } from '../ui'

export interface Favorite {
  id: number
  text: string
}

let favorites: Favorite[] | null = null
let loading = false
const listeners = new Set<() => void>()

function set(value: Favorite[] | null) {
  favorites = value
  for (const l of listeners) l()
}

export function useFavorites(): Favorite[] {
  const all = useSyncExternalStore((l) => (listeners.add(l), () => listeners.delete(l)), () => favorites)
  useEffect(() => {
    if (all || loading) return
    loading = true
    api<{ favorites: Favorite[] }>('favorites').then((d) => set(d.favorites), () => {}).finally(() => (loading = false))
  }, [all])
  return all ?? []
}

export async function keepFavorite(text: string, on: boolean) {
  try {
    set((await api<{ favorites: Favorite[] }>('favorite', { text, on })).favorites)
    toast(t(on ? 'favorite_added' : 'favorite_removed'))
  } catch (e) {
    failed(e)
  }
}

export const forgetFavorites = () => set(null)
