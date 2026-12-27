// The one question: "What do my sources say, and where did it go?" Everything read from location history,
// calendars and photos, by day, each with the entry it was grouped into. "Read this month" runs the import
// for the month on screen; running it again only adds what is new and leaves what you have changed.
import { useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import {
  AsyncButton,
  Button,
  DataView,
  EmptyState,
  format,
  PageHeader,
  Skeleton,
  TextLink,
  useAsyncAction,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { api, type Imported, type InboxItem, keys, sources } from '../api'
import { dayName, isMonth, monthName, shiftMonth, today } from '../dates'

/** What an import did, in a sentence, naming any source the database does not hold. */
export function describeImport(r: Imported): string {
  const did = `${format.count(r.found, 'thing', 'things')} read, ${format.integer(r.new)} new, ${format.count(r.proposed, 'entry', 'entries')} proposed.`
  return r.missing.length ? `${did} Not in this database: ${r.missing.join(', ')}.` : did
}

const lastDay = (month: string) => {
  const [y, m] = month.split('-').map(Number)
  return `${month}-${String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, '0')}`
}

export function InboxScreen() {
  const queryClient = useQueryClient()
  const [month, setMonth] = useSearchParam('month', { default: today().slice(0, 7), parse: isMonth })
  const load = useLoad({
    queryKey: [...keys.inbox, month],
    queryFn: () => api.get('/api/inbox', { query: { month } }),
  })
  const [done, setDone] = useState<{ month: string; text: string }>()
  const read = useAsyncAction(async () => {
    const r = await api.post('/api/inbox/import', { json: { first: `${month}-01`, last: lastDay(month) } })
    setDone({ month, text: describeImport(r) })
    await queryClient.invalidateQueries({ queryKey: keys.entries })
  })

  return (
    <>
      <PageHeader
        title="Inbox"
        scope={monthName(month)}
        finding={done?.month === month ? { text: done.text } : undefined}
        actions={
          <>
            <Button size="icon" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))}>
              <ChevronLeft aria-hidden />
            </Button>
            <Button size="icon" aria-label="Next month" onClick={() => setMonth(shiftMonth(month, 1))}>
              <ChevronRight aria-hidden />
            </Button>
            <AsyncButton
              variant="default"
              onClick={() => void read.run()}
              phase={read.phase}
              error={read.error}
              labels={{ idle: 'Read this month', pending: 'Reading…', done: 'Read' }}
            />
          </>
        }
      />
      <DataView
        state={load}
        isEmpty={d => d.length === 0}
        skeleton={<Skeleton className="h-96 w-full" />}
        empty={<EmptyState title="Nothing read yet">Read this month to see what your sources say.</EmptyState>}
      >
        {items => <Days items={items} />}
      </DataView>
    </>
  )
}

function Days({ items }: { items: InboxItem[] }) {
  const days = [...new Set(items.map(i => i.day))]
  return (
    <div className="grid gap-6">
      {days.map(day => (
        <section key={day} aria-labelledby={`on-${day}`} className="grid gap-2">
          <h2 id={`on-${day}`} className="type-heading">
            <TextLink to={`/?month=${day.slice(0, 7)}&day=${day}`}>{dayName(day)}</TextLink>
          </h2>
          <ul className="grid gap-2">
            {items
              .filter(i => i.day === day)
              .map(i => (
                <li key={i.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <span className="type-body-sm text-muted-foreground tabular-nums">{i.time ?? 'All day'}</span>
                  <span className="type-body-sm">{i.title}</span>
                  <span className="type-caption text-muted-foreground">{sources[i.source]}</span>
                  {i.entry_id ? (
                    <span className="type-caption">
                      <TextLink to={`/entries/${i.entry_id}`}>{i.entry_title}</TextLink>
                    </span>
                  ) : (
                    <span className="type-caption text-muted-foreground">{i.ignored ? 'Set aside' : 'Not grouped'}</span>
                  )}
                </li>
              ))}
          </ul>
        </section>
      ))}
    </div>
  )
}
