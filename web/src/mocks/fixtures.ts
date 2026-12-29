// Sample data for the mock server: the same records answer the tests, the stories and the screenshots.
// Every name and place is made up. Dates are fixed, so screenshots do not change from day to day.
import type { Entry, Evidence, InboxItem, Proposal, Settings, SystemStatus } from '../api'

export const defaultSettings: Settings = { timezone: 'Europe/London', mail_model: 'claude-haiku-5-5-api' }

const evidence = (id: number, source: Evidence['source'], title: string, extra: Partial<Evidence> = {}): Evidence => ({
  id,
  source,
  title,
  link: null,
  place: null,
  lat: null,
  lon: null,
  people: [],
  seen: null,
  facts: [],
  ...extra,
})

const entry = (id: number, date: string, title: string, extra: Partial<Entry>): Entry => ({
  id,
  title,
  date,
  days: [date],
  kind: 'appointment',
  status: 'possible',
  confirmed_by_hand: false,
  proposed: false,
  start: null,
  end: null,
  end_date: null,
  place: null,
  notes: null,
  evidence: [],
  ...extra,
})

export const theatre = entry(1, '2026-11-06', 'The theatre', {
  kind: 'event',
  status: 'confirmed',
  start: '19:30',
  end: '22:00',
  place: 'Harbour Playhouse',
  evidence: [
    evidence(1, 'google_calendar', 'Theatre with Grace'),
    evidence(2, 'gmail', 'Your tickets for Friday', { link: 'https://mail.example.com/tickets' }),
    evidence(3, 'places', 'Stay at Harbour Playhouse', {
      seen: '19:12 to 22:14',
      place: 'Harbour Playhouse',
      facts: [{ label: 'Matched on', value: 'title words, the date' }],
    }),
  ],
})

/** What the server holds in the healthy state. */
export const initialEntries: Entry[] = [
  theatre,
  entry(2, '2026-11-09', 'Dentist', { start: '09:00', evidence: [evidence(4, 'google_calendar', 'Dentist check-up')] }),
  entry(3, '2026-11-14', 'Weekend on the coast', {
    kind: 'journey',
    days: ['2026-11-14', '2026-11-15'],
    end_date: '2026-11-15',
    evidence: [evidence(5, 'photo', 'Photo on the pier', { seen: '14:05', people: ['Ada'], lat: 51.5, lon: -0.1 })],
  }),
  entry(4, '2026-11-27', 'Concert', { kind: 'event', status: 'future', start: '20:00', place: 'Town Hall' }),
]

export const GB = 1e9

const home = (total: number, free: number) => [
  { name: 'home', path: '/home/ada/.diem', exists: true, total_bytes: total, free_bytes: free },
]

export const systemStatus: SystemStatus = {
  version: '0.1.0',
  commit: '1427b94c0ffee5ea1d2b3c4d5e6f708192a3b4c5',
  python: '3.13.1',
  platform: 'Linux-6.8.0-x86_64-with-glibc2.39',
  started_at: '2026-11-09T08:00:00Z',
  folders: home(512 * GB, 210.4 * GB),
  services: [],
  entries: initialEntries.length,
  home_bytes: 18_432,
}

/** The same server with its disk past the "nearly full" threshold. */
export const systemNearlyFull: SystemStatus = { ...systemStatus, home_bytes: 2.4 * GB, folders: home(512 * GB, 20 * GB) }

const found = (
  id: number,
  day: string,
  time: string | null,
  source: InboxItem['source'],
  title: string,
  entry: number | null,
): InboxItem => ({
  id,
  source,
  title,
  day,
  time,
  entry_id: entry,
  entry_title: entry ? (initialEntries.find(e => e.id === entry)?.title ?? null) : null,
  ignored: entry === null && time !== null,
})

export const initialInbox: InboxItem[] = [
  found(1, '2026-11-06', '19:12', 'places', 'At Harbour Playhouse', 1),
  found(2, '2026-11-06', '19:30', 'google_calendar', 'Theatre with Grace', 1),
  found(3, '2026-11-02', '08:05', 'photo', 'IMG_0412.jpg', null),
  found(4, '2026-11-02', null, 'google_calendar', 'Half term', null),
]

export const initialProposals: (Proposal & { queue: 'sure' | 'check' })[] = [
  {
    queue: 'sure',
    why: 'Booking confirmed for a time',
    entry: entry(21, '2026-10-02', 'Night train north', { start: '21:15', proposed: true }),
  },
  {
    queue: 'sure',
    why: 'You were there',
    entry: entry(22, '2026-09-18', 'Open studios', { place: 'Mill Lane', proposed: true }),
  },
  {
    queue: 'check',
    why: 'Arranged by email',
    entry: entry(23, '2026-10-07', 'Boiler service', {
      start: '09:00',
      proposed: true,
      evidence: [
        evidence(31, 'gmail', 'Re: Boiler', {
          link: 'https://mail.example.com/boiler',
          facts: [{ label: 'Matched on', value: 'agreed: Re: Boiler' }],
        }),
        evidence(32, 'google_calendar', 'Boiler', { seen: '09:00' }),
      ],
    }),
  },
]
