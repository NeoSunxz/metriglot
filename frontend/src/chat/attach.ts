import { useState } from 'react'
import { api, type Attached } from '../api'
import { t } from '../i18n'
import { failed } from '../ui'

const SIDE = 1568 // pixels: AI services shrink larger pictures anyway
export const ACCEPTED = 'image/*,.xlsx,.xlsm,.csv,.tsv,.txt'
const AT_ONCE = 4

/** Smaller, and without what cameras write into the file, such as the place. */
async function shrunk(file: File): Promise<Blob> {
  const image = await createImageBitmap(file)
  const scale = Math.min(1, SIDE / Math.max(image.width, image.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(image.width * scale)
  canvas.height = Math.round(image.height * scale)
  const pen = canvas.getContext('2d')!
  pen.fillStyle = '#fff'
  pen.fillRect(0, 0, canvas.width, canvas.height)
  pen.drawImage(image, 0, 0, canvas.width, canvas.height)
  return new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error('image'))), 'image/jpeg', 0.9))
}

const base64 = (content: Blob) =>
  new Promise<string>((done, fail) => {
    const reader = new FileReader()
    reader.onload = () => done(String(reader.result).split(',')[1] ?? '')
    reader.onerror = () => fail(reader.error)
    reader.readAsDataURL(content)
  })

async function upload(file: File): Promise<Attached> {
  let content: Blob = file
  if (file.type.startsWith('image/'))
    content = await shrunk(file).catch(() => {
      throw new Error(t('file_unreadable', { name: file.name }))
    })
  if (content.size > 10 * 1024 * 1024) throw new Error(t('file_too_large'))
  return api<Attached>('attachment/add', { name: file.name.slice(-200), data: await base64(content) })
}

export function useAttachments() {
  const [files, setFiles] = useState<Attached[]>([])
  const [loading, setLoading] = useState(0)

  async function add(wanted: File[]) {
    const room = AT_ONCE - files.length - loading
    if (wanted.length > room) failed(new Error(t('files_at_once', { n: AT_ONCE })))
    const chosen = wanted.slice(0, Math.max(0, room))
    setLoading((n) => n + chosen.length)
    for (const file of chosen) {
      try {
        const done = await upload(file)
        setFiles((all) => [...all, done])
      } catch (e) {
        failed(e)
      }
      setLoading((n) => n - 1)
    }
  }
  return { files, loading, add, remove: (id: string) => setFiles(files.filter((f) => f.id !== id)), clear: () => setFiles([]) }
}

/** Cells copied from a spreadsheet, or pictures. Anything else is ordinary text. */
export function pasted(data: DataTransfer): File[] {
  const text = data.getData('text/plain').replace(/\s+$/, '')
  const lines = text.split(/\r?\n/)
  if (lines.length > 1 && lines.slice(0, 2).every((l) => l.includes('\t')))
    return [new File([text], t('pasted_table'), { type: 'text/tab-separated-values' })]
  return [...data.files].filter((f) => f.type.startsWith('image/'))
}
