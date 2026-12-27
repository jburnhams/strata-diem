// The one question: "Where was I, and what did I do?" A month shows which days have something and how
// sure each entry is (solid: confirmed; dashed: possible; quiet: still to come); the chosen day is read
// below, each entry with where it was and what says so. Month and day are in the URL.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import {
  Button,
  ButtonLink,
  DataView,
  EmptyState,
  format,
  MonthCalendar,
  type MonthCalendarItem,
  PageHeader,
  Skeleton,
  Status,
  TextLink,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { useSearchParams } from 'react-router'
import { api, type Entry, keys, kinds, sources, statuses } from '../api'
import { dayName, isDay, isMonth, monthName, shiftMonth, timeRange, today } from '../dates'

/** Each day's entries, as the calendar draws them. */
export function byDay(entries: Entry[]): Map<string, MonthCalendarItem[]> {
  const days = new Map<string, MonthCalendarItem[]>()
  for (const e of entries)
    for (const day of e.days) {
      const { word, mark } = statuses[e.status]
      const list = days.get(day) ?? []
      list.push({ id: String(e.id), text: e.title, tone: mark, state: word.toLowerCase() })
      days.set(day, list)
    }
  return days
}

/** The month in a sentence: how much is confirmed and how much still wants evidence. */
export function describeMonth(entries: Entry[]): string {
  if (!entries.length) return 'Nothing recorded this month.'
  const count = (s: Entry['status']) => entries.filter(e => e.status === s).length
  const parts = [`${format.integer(count('confirmed'))} confirmed`, `${format.integer(count('possible'))} possible`]
  if (count('future')) parts.push(`${format.integer(count('future'))} still to come`)
  return `${format.count(entries.length, 'entry', 'entries')}: ${parts.join(', ')}.`
}

export function CalendarScreen() {
  const now = today()
  const [day] = useSearchParam('day', { default: '', parse: isDay })
  const [monthParam] = useSearchParam('month', { default: '', parse: isMonth })
  const [, setParams] = useSearchParams()
  const month = monthParam || (day || now).slice(0, 7)
  const chosen = day.startsWith(month) ? day : now.startsWith(month) ? now : `${month}-01`
  const load = useLoad({ queryKey: keys.month(month), queryFn: () => api.get('/api/entries', { query: { month } }) })

  // Both params move together, so they are written in one update.
  const go = (nextMonth: string, nextDay?: string) =>
    setParams(
      p => {
        p.set('month', nextMonth)
        if (nextDay) p.set('day', nextDay)
        else p.delete('day')
        return p
      },
      { replace: true },
    )

  return (
    <>
      <PageHeader
        title={monthName(month)}
        scope="Where you were and what you did"
        finding={load.status === 'ready' ? { text: describeMonth(load.data) } : undefined}
        actions={
          <>
            <Button size="icon" aria-label="Previous month" onClick={() => go(shiftMonth(month, -1))}>
              <ChevronLeft aria-hidden />
            </Button>
            <Button onClick={() => go(now.slice(0, 7), now)}>Today</Button>
            <Button size="icon" aria-label="Next month" onClick={() => go(shiftMonth(month, 1))}>
              <ChevronRight aria-hidden />
            </Button>
            <ButtonLink to={`/new?date=${chosen}`} variant="default">
              Add entry
            </ButtonLink>
          </>
        }
      />
      <DataView
        state={load}
        isEmpty={() => false}
        skeleton={<Skeleton className="h-96 w-full" />}
        empty={<EmptyState title="Nothing recorded">Add an entry to start this month.</EmptyState>}
      >
        {entries => (
          <div className="grid gap-6">
            <MonthCalendar
              label={`What happened in ${monthName(month)}`}
              month={month}
              items={byDay(entries)}
              selected={chosen}
              today={now}
              onSelect={d => go(month, d)}
            />
            <Day day={chosen} entries={entries.filter(e => e.days.includes(chosen))} />
          </div>
        )}
      </DataView>
    </>
  )
}

function Day({ day, entries }: { day: string; entries: Entry[] }) {
  return (
    <section aria-labelledby="day" className="grid gap-3">
      <h2 id="day" className="type-heading">
        {dayName(day)}
      </h2>
      {entries.length === 0 ? (
        <p className="type-body-sm text-muted-foreground">Nothing recorded on this day.</p>
      ) : (
        <ul className="grid gap-3">
          {entries.map(e => (
            <li key={e.id} className="grid gap-1 rounded-surface border border-border p-3">
              <div className="flex flex-wrap items-center gap-3">
                <span className="type-body-sm text-muted-foreground tabular-nums">{timeRange(e.start, e.end)}</span>
                <TextLink to={`/entries/${e.id}`}>{e.title}</TextLink>
                <Status tone={statuses[e.status].tone}>{statuses[e.status].word}</Status>
              </div>
              <p className="type-body-sm text-muted-foreground">
                {[kinds[e.kind], e.place, e.evidence.length ? e.evidence.map(v => sources[v.source]).join(', ') : 'No sources yet']
                  .filter(Boolean)
                  .join(' · ')}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
