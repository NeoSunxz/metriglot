// The AI writes [[r2]] or [[r2 bar]] where a result belongs.
const MARK = /\[\[(r\d+)(?:[ \t]+(\w+))?\]\]/

export interface Piece {
  text: string
  result?: string // shown below the text
  view?: string
}

export function split(text: string): Piece[] {
  // While it is written, the end may be half a mark.
  const parts = text.replace(/\[(\[[^\]\n]*\]?)?$/, '').split(MARK)
  const pieces: Piece[] = []
  for (let i = 0; i < parts.length; i += 3)
    pieces.push({ text: parts[i]!.trim(), result: parts[i + 1], view: parts[i + 2] })
  return pieces.filter((p) => p.text || p.result)
}

/** To copy, or to show in a list. */
export const plain = (text: string) =>
  split(text).map((p) => p.text).filter(Boolean).join('\n\n').replaceAll('**', '')
