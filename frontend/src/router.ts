import { useSyncExternalStore } from 'react'

// Addresses look like /#/c/<conversation>, so the server only has to know one page.
const read = () => window.location.hash.replace(/^#\/?/, '')

function subscribe(changed: () => void) {
  window.addEventListener('hashchange', changed)
  return () => window.removeEventListener('hashchange', changed)
}

export const useRoute = () => useSyncExternalStore(subscribe, read).split('/')

export function go(path: string, replace = false) {
  if (replace) window.location.replace(`#/${path}`)
  else window.location.hash = `/${path}`
}
