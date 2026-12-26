import { useState } from 'react'
import { failed } from '../ui'
import type { savePptx } from './pptx'

/** The part that writes slides is large, so it is loaded when somebody wants one. */
export function usePptx() {
  const [busy, setBusy] = useState(false)
  async function save(report: Parameters<typeof savePptx>[0]) {
    setBusy(true)
    try {
      await (await import('./pptx')).savePptx(report)
    } catch (e) {
      failed(e)
    }
    setBusy(false)
  }
  return { busy, save }
}
