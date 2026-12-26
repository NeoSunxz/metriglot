import type { Result, View } from '../api'

export interface Figure {
  /** Which of the stored results it shows. The server does not accept numbers from the page. */
  result: string
  title: string
  view?: View | null
  note?: string
  wide?: boolean
}

export interface Section {
  title: string
  text: string
  figures: Figure[]
}

export interface Content {
  title: string
  start: string | null
  end: string | null
  summary: string
  sections: Section[]
}

export interface ReportEntry {
  id: string
  title: string
  author: string
  shared: boolean
  mine: boolean
  created_at: string
  updated_at: string
  start: string | null
  end: string | null
  summary: string
}

export type Stored = Result & { at?: string }

export interface Report extends Omit<ReportEntry, 'summary'>, Content {
  results: Record<string, Stored>
  question: string | null
  ai_model: string | null
  version: number
  can_undo: boolean
  link?: ShareLink | null
}

export interface ShareLink {
  expires_at: string
  opened: number
}

/** Without what concerns only people with an account. */
export type PublicReport = Content &
  Pick<Report, 'author' | 'created_at' | 'version' | 'results' | 'ai_model'> & { expires_at: string }
