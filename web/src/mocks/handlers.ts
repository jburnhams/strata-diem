// The mock server: MSW handlers for every endpoint the app calls, answering like a healthy server.
// One set serves the jsdom tests, Storybook and the visual suite. The named handlers below each put
// one route into another state: `server.use(entriesError)`.
import { delay, HttpResponse, http } from 'msw'
import type { Entry, EntryIn, EvidenceIn, Settings } from '../api'
import { defaultSettings, initialEntries, initialInbox, initialProposals, systemNearlyFull as nearlyFull, systemStatus } from './fixtures'

/** What the mock server holds. Writes change it, so a test can add an entry and see it listed. */
export const mock = {
  settings: { ...defaultSettings } as Settings,
  entries: structuredClone(initialEntries),
  proposals: structuredClone(initialProposals),
  answered: [] as { answer: string; ids: number[] }[],
}

export function resetMock() {
  mock.settings = { ...defaultSettings }
  mock.entries = structuredClone(initialEntries)
  mock.proposals = structuredClone(initialProposals)
  mock.answered = []
}

// Matched as paths, so they answer whatever origin and base the app runs under.
const at = (path: string) => `*${path}`

const refused = (detail: string, status = 400) => HttpResponse.json({ detail, payload: null }, { status })

const find = (id: unknown) => mock.entries.find(e => e.id === Number(id))
const missing = (id: unknown) => refused(`There is no entry ${String(id)}.`, 404)

const typed = (b: EntryIn): Partial<Entry> => ({
  title: b.title,
  kind: b.kind,
  date: b.date,
  days: [b.date],
  start: b.start?.slice(0, 5) ?? null,
  end: b.end?.slice(0, 5) ?? null,
  end_date: b.end_date ?? null,
  place: b.place ?? null,
  notes: b.notes ?? null,
})

export const handlers = [
  http.get(at('/api/health'), () => HttpResponse.json({ ok: true, version: systemStatus.version, commit: systemStatus.commit })),
  http.get(at('/api/system'), () => HttpResponse.json({ ...systemStatus, entries: mock.entries.length })),
  http.get(at('/api/settings'), () => HttpResponse.json(mock.settings)),
  http.put(at('/api/settings'), async ({ request }) => {
    mock.settings = { ...mock.settings, ...((await request.json()) as Partial<Settings>) }
    return HttpResponse.json(mock.settings)
  }),
  http.get(at('/api/review'), ({ request }) => {
    const q = new URL(request.url).searchParams
    const year = q.get('year')
    const all = mock.proposals.filter(p => !year || p.entry.date.startsWith(year))
    const items = all.filter(p => p.queue === q.get('queue'))
    const sure = all.filter(p => p.queue === 'sure').length
    const offset = Number(q.get('offset') ?? 0)
    return HttpResponse.json({
      items: items.slice(offset, offset + Number(q.get('limit') ?? 50)),
      total: items.length,
      sure,
      check: all.length - sure,
      years: [...new Set(mock.proposals.map(p => Number(p.entry.date.slice(0, 4))))],
    })
  }),
  http.post(at('/api/review/:answer'), async ({ params, request }) => {
    const { ids } = (await request.json()) as { ids: number[] }
    mock.answered.push({ answer: String(params.answer), ids })
    mock.proposals = mock.proposals.filter(p => !ids.includes(p.entry.id))
    return HttpResponse.json({ done: ids.length })
  }),
  http.get(at('/api/inbox'), ({ request }) => {
    const month = new URL(request.url).searchParams.get('month') ?? ''
    return HttpResponse.json(initialInbox.filter(i => i.day.startsWith(month)))
  }),
  http.post(at('/api/inbox/import'), () => HttpResponse.json({ found: 3, new: 1, proposed: 1, nights: 30, missing: [] })),
  http.get(at('/api/entries'), ({ request }) => {
    const month = new URL(request.url).searchParams.get('month') ?? ''
    return HttpResponse.json(mock.entries.filter(e => e.days.some(d => d.startsWith(month))))
  }),
  http.post(at('/api/entries'), async ({ request }) => {
    const id = Math.max(0, ...mock.entries.map(e => e.id)) + 1
    const made = { id, status: 'possible', confirmed_by_hand: false, evidence: [], ...typed((await request.json()) as EntryIn) } as Entry
    mock.entries.push(made)
    return HttpResponse.json(made)
  }),
  http.get(at('/api/entries/:id'), ({ params }) => {
    const e = find(params.id)
    return e ? HttpResponse.json(e) : missing(params.id)
  }),
  http.put(at('/api/entries/:id'), async ({ params, request }) => {
    const e = find(params.id)
    if (!e) return missing(params.id)
    Object.assign(e, typed((await request.json()) as EntryIn))
    return HttpResponse.json(e)
  }),
  http.delete(at('/api/entries/:id'), ({ params }) => {
    const e = find(params.id)
    if (!e) return missing(params.id)
    mock.entries = mock.entries.filter(x => x !== e)
    return HttpResponse.json(e)
  }),
  http.put(at('/api/entries/:id/confirmation'), async ({ params, request }) => {
    const e = find(params.id)
    if (!e) return missing(params.id)
    const { confirmed } = (await request.json()) as { confirmed: boolean }
    Object.assign(e, { confirmed_by_hand: confirmed, status: confirmed ? 'confirmed' : 'possible' })
    return HttpResponse.json(e)
  }),
  http.post(at('/api/entries/:id/evidence'), async ({ params, request }) => {
    const e = find(params.id)
    if (!e) return missing(params.id)
    const b = (await request.json()) as EvidenceIn
    if (b.link && !/^https?:\/\//.test(b.link)) return refused('A link starts with http:// or https://.')
    const id = 1 + Math.max(0, ...mock.entries.flatMap(x => x.evidence.map(v => v.id)))
    e.evidence.push({
      id,
      source: b.source,
      title: b.title,
      link: b.link ?? null,
      place: null,
      lat: null,
      lon: null,
      people: [],
      seen: null,
      facts: [],
    })
    return HttpResponse.json(e)
  }),
  http.delete(at('/api/entries/:id/evidence/:evidence'), ({ params }) => {
    const e = find(params.id)
    if (!e) return missing(params.id)
    e.evidence = e.evidence.filter(v => v.id !== Number(params.evidence))
    return HttpResponse.json(e)
  }),
]

const down = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })

export const entriesLoading = http.get(at('/api/entries'), () => delay('infinite'))
export const entriesEmpty = http.get(at('/api/entries'), () => HttpResponse.json([]))
export const entriesError = http.get(at('/api/entries'), down)
export const saveEntryFails = http.post(at('/api/entries'), down)

export const systemLoading = http.get(at('/api/system'), () => delay('infinite'))
export const systemError = http.get(at('/api/system'), down)
export const systemNearlyFull = http.get(at('/api/system'), () => HttpResponse.json(nearlyFull))

export const settingsLoading = http.get(at('/api/settings'), () => delay('infinite'))
export const settingsError = http.get(at('/api/settings'), down)
export const saveSettingsFails = http.put(at('/api/settings'), down)
/** A server installed from a wheel (no source commit) whose home folder's disk could not be read. */
export const systemUnread = http.get(at('/api/system'), () => HttpResponse.json({ ...systemStatus, commit: null, folders: [] }))

export const importMissing = http.post(at('/api/inbox/import'), () =>
  HttpResponse.json({ found: 0, new: 0, proposed: 0, nights: 0, missing: ['pim.events', 'garmin.daily'] }),
)

export const reviewError = http.get(at('/api/review'), down)
export const reviewEmpty = http.get(at('/api/review'), () => HttpResponse.json({ items: [], total: 0, sure: 0, check: 0, years: [] }))
