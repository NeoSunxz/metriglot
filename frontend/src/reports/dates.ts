import { language } from '../i18n'

/** The days a report is about. */
export function describeDates(start: string | null, end: string | null): string {
  const show = new Intl.DateTimeFormat(language(), { dateStyle: 'long', timeZone: 'UTC' })
  return [start, end].filter((d) => d !== null).map((d) => show.format(new Date(`${d}T00:00:00Z`))).join(' – ')
}
