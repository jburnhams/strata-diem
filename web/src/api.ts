// The server's endpoints, typed from the server itself: `./diem openapi` writes web/openapi.json and
// `npm run api-types` turns it into api.generated.ts, so a route change shows up here as a type error.
// Days and times arrive already in the configured time zone (`date`, `start`, `days`), so nothing here
// converts an instant.
import { createTypedApi, type Tone } from 'strata-react'
import type { paths, Schema } from './api.generated'

export type Entry = Schema<'EntryOut'>
export type EntryIn = Schema<'EntryIn'>
export type Evidence = Schema<'EvidenceOut'>
export type EvidenceIn = Schema<'EvidenceIn'>
export type Kind = Entry['kind']
export type Source = Evidence['source']
export type EntryStatus = Entry['status']
export type InboxItem = Schema<'InboxItem'>
export type Imported = Schema<'Imported'>
export type Proposal = Schema<'Proposal'>
export type Queued = Schema<'Queued'>
export type Settings = Schema<'DiemSettings'>
export type SystemStatus = Schema<'StrataDiemSystemInfo'>
export type Folder = Schema<'Folder'>

export const api = createTypedApi<paths>()

/** The query keys the screens share, so a write can invalidate every read it changes. */
export const keys = {
  entries: ['entries'],
  month: (month: string) => ['entries', 'month', month],
  entry: (id: number) => ['entries', 'one', id],
  inbox: ['entries', 'inbox'],
  review: ['entries', 'review'],
  settings: ['settings'],
  system: ['system'],
} as const

export const kinds: Record<Kind, string> = {
  appointment: 'Appointment',
  event: 'Event',
  journey: 'Journey',
  visit: 'Visit',
  activity: 'Activity',
  other: 'Other',
}

export const sources: Record<Source, string> = {
  google_calendar: 'Google Calendar',
  gmail: 'Gmail',
  places: 'Places',
  photo: 'Photo',
  other: 'Other',
}

/** How each status is said and drawn: the calendar's tone and the lozenge's. */
export const statuses: Record<EntryStatus, { word: string; tone: Tone; mark: 'solid' | 'dashed' | 'quiet' }> = {
  confirmed: { word: 'Confirmed', tone: 'success', mark: 'solid' },
  possible: { word: 'Possible', tone: 'warning', mark: 'dashed' },
  future: { word: 'Future', tone: 'neutral', mark: 'quiet' },
}
