// Calendar arithmetic on `YYYY-MM` and `YYYY-MM-DD` strings, in UTC so no time zone moves a day.
import { format } from 'strata-react'

/** Today on this device, as `YYYY-MM-DD`. */
export function today(now = new Date()): string {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

export const isMonth = (s: string): s is string => /^\d{4}-(0[1-9]|1[0-2])$/.test(s)
export const isDay = (s: string): s is string =>
  /^\d{4}-\d{2}-\d{2}$/.test(s) && !Number.isNaN(Date.parse(s)) && new Date(s).toISOString().startsWith(s)

export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1 + by, 1)).toISOString().slice(0, 7)
}

export const monthName = (month: string) =>
  new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${month}-01T12:00:00Z`))

export const dayName = (day: string) => format.date(`${day}T12:00:00Z`)

/** "19:30 to 22:00", "19:30", or "All day". */
export const timeRange = (start: string | null, end: string | null) => (start ? (end ? `${start} to ${end}` : start) : 'All day')
