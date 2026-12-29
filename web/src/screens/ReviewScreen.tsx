// The one question: "Which of these proposals really happened?" Two queues: "Sure" is a dense list to tick and
// approve many at once; "To check" shows each with everything that says so. Yes and no both wait a few seconds
// with Undo before they are sent. The queue, year and page are in the URL.
import { useQueryClient } from '@tanstack/react-query'
import { Check, X } from 'lucide-react'
import {
  BulkBar,
  Button,
  Checkbox,
  DataView,
  EmptyState,
  format,
  NativeSelect,
  PageHeader,
  Skeleton,
  TextLink,
  ToggleGroup,
  UndoBar,
  useLoad,
  useSearchParam,
  useSelection,
  useUndoable,
} from 'strata-react'
import { api, keys, type Proposal, type Queued, sources } from '../api'
import { dayName } from '../dates'

export const PAGE = 50

type QueueName = 'sure' | 'check'
type Answer = 'approve' | 'reject'

const isQueue = (v: string): v is QueueName => v === 'sure' || v === 'check'
const isNumber = (v: string) => /^\d+$/.test(v)

export function ReviewScreen() {
  const [queue, setQueue] = useSearchParam<QueueName>('queue', { default: 'sure', parse: isQueue })
  const [year, setYear] = useSearchParam<string>('year', { default: '', parse: isNumber })
  const [page, setPage] = useSearchParam<string>('page', { default: '1', parse: isNumber })
  const offset = (Math.max(Number(page), 1) - 1) * PAGE
  const load = useLoad({
    queryKey: [...keys.review, queue, year, offset],
    queryFn: () => api.get('/api/review', { query: { queue, offset, limit: PAGE, ...(year ? { year: Number(year) } : {}) } }),
  })

  return (
    <>
      <PageHeader
        title="Review"
        scope={year || 'All years'}
        finding={
          load.status === 'ready'
            ? { text: `${format.integer(load.data.sure)} sure, ${format.integer(load.data.check)} to check.` }
            : undefined
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <ToggleGroup
          label="Queue"
          value={queue}
          onChange={v => {
            setPage('1')
            setQueue(v as QueueName)
          }}
          options={[
            { value: 'sure', label: 'Sure' },
            { value: 'check', label: 'To check' },
          ]}
        />
        {load.status === 'ready' && load.data.years.length > 0 ? (
          <NativeSelect
            aria-label="Year"
            className="w-auto"
            value={year}
            onChange={e => {
              setPage('1')
              setYear(e.target.value)
            }}
          >
            <option value="">All years</option>
            {load.data.years.map(y => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </NativeSelect>
        ) : null}
      </div>
      <DataView
        state={load}
        isEmpty={d => d.total === 0}
        skeleton={<Skeleton className="h-96 w-full" />}
        empty={<EmptyState title="Nothing to review">Every proposal here has been answered.</EmptyState>}
      >
        {data => <Queue key={`${queue}-${year}-${offset}`} data={data} queue={queue} offset={offset} onPage={setPage} />}
      </DataView>
    </>
  )
}

function Queue({ data, queue, offset, onPage }: { data: Queued; queue: QueueName; offset: number; onPage: (page: string) => void }) {
  const queryClient = useQueryClient()
  const undoable = useUndoable()
  const shown = data.items.filter(p => !undoable.isRemoved(String(p.entry.id)))
  const selection = useSelection(shown, p => String(p.entry.id))

  const answer = (answer: Answer, chosen: Proposal[]) => {
    const ids = chosen.map(p => p.entry.id)
    const what = chosen.length === 1 ? chosen[0].entry.title : format.count(chosen.length, 'entry', 'entries')
    const said = answer === 'approve' ? 'Approved' : 'Rejected'
    undoable.schedule({
      id: String(ids[0]),
      ids: ids.map(String),
      message: `${said} ${what}`,
      failure: `Could not ${answer} ${what}`,
      commit: async () => {
        await api.post(`/api/review/${answer}`, { json: { ids } })
        await queryClient.invalidateQueries({ queryKey: keys.entries })
      },
    })
    selection.clear()
  }

  const pick = (p: Proposal, on: boolean) => {
    const next = new Set(selection.selected)
    if (on) next.add(String(p.entry.id))
    else next.delete(String(p.entry.id))
    selection.onChange(next)
  }

  return (
    <div className="grid gap-4">
      {/* stays in view however far down the list is ticked */}
      <div className="sticky top-0 z-10 bg-background">
        {selection.count > 0 ? (
          <BulkBar count={selection.count} noun={['entry', 'entries']} onClear={selection.clear}>
            <Button onClick={() => answer('reject', selection.selectedRows)}>
              <X aria-hidden /> Reject {format.integer(selection.count)}
            </Button>
            <Button variant="default" onClick={() => answer('approve', selection.selectedRows)}>
              <Check aria-hidden /> Approve {format.integer(selection.count)}
            </Button>
          </BulkBar>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Checkbox
          label={`Select all ${format.integer(shown.length)} shown`}
          checked={selection.count === 0 ? false : selection.count === shown.length ? true : 'mixed'}
          onCheckedChange={on => selection.onChange(on ? new Set(shown.map(p => String(p.entry.id))) : new Set<string>())}
        />
      </div>
      <ul className={queue === 'sure' ? 'grid gap-1' : 'grid gap-4'}>
        {shown.map(p => {
          const chosen = selection.selected.has(String(p.entry.id))
          const box = (
            <Checkbox
              hideLabel
              label={`Choose ${p.entry.title}, ${dayName(p.entry.date)}`}
              checked={chosen}
              onCheckedChange={on => pick(p, on)}
            />
          )
          return (
            <li key={p.entry.id}>{queue === 'sure' ? <Row p={p} box={box} /> : <Card p={p} box={box} onAnswer={a => answer(a, [p])} />}</li>
          )
        })}
      </ul>
      {data.total > PAGE ? (
        <nav aria-label="Pages" className="flex items-center gap-3">
          <Button disabled={offset === 0} onClick={() => onPage(String(offset / PAGE))}>
            Newer
          </Button>
          <span className="type-caption text-muted-foreground">
            {format.integer(offset + 1)} to {format.integer(Math.min(offset + PAGE, data.total))} of {format.integer(data.total)}
          </span>
          <Button disabled={offset + PAGE >= data.total} onClick={() => onPage(String(offset / PAGE + 2))}>
            Older
          </Button>
        </nav>
      ) : null}
      <UndoBar undoable={undoable} />
    </div>
  )
}

const when = (p: Proposal) => `${dayName(p.entry.date)}, ${p.entry.start ?? 'all day'}`

function Row({ p, box }: { p: Proposal; box: React.ReactNode }) {
  return (
    <div className="flex items-baseline gap-3">
      {box}
      <div className="flex min-w-0 flex-wrap items-baseline gap-x-3">
        <TextLink to={`/entries/${p.entry.id}`}>{p.entry.title}</TextLink>
        <span className="type-caption text-muted-foreground tabular-nums">{when(p)}</span>
        {p.entry.place ? <span className="type-caption">{p.entry.place}</span> : null}
        <span className="type-caption text-muted-foreground">{p.why}</span>
      </div>
    </div>
  )
}

function Card({ p, box, onAnswer }: { p: Proposal; box: React.ReactNode; onAnswer: (a: Answer) => void }) {
  return (
    <article aria-label={p.entry.title} className="grid gap-2 rounded-lg border p-4">
      <header className="flex items-baseline gap-3">
        {box}
        <div className="min-w-0">
          <h2 className="type-heading">
            <TextLink to={`/entries/${p.entry.id}`}>{p.entry.title}</TextLink>
          </h2>
          <p className="type-caption text-muted-foreground">{[when(p), p.entry.place, p.why].filter(Boolean).join(' · ')}</p>
        </div>
      </header>
      <ul className="grid gap-2">
        {p.entry.evidence.map(e => (
          <li key={e.id} className="grid gap-1">
            <p className="type-body-sm">
              <span className="text-muted-foreground">{sources[e.source]}: </span>
              {e.link ? (
                <a className="underline" href={e.link} target="_blank" rel="noreferrer">
                  {e.title}
                </a>
              ) : (
                e.title
              )}
              {e.seen ? <span className="type-caption text-muted-foreground"> {e.seen}</span> : null}
            </p>
            {e.facts.map(f => (
              <p key={f.label} className="type-caption line-clamp-3 break-words">
                <span className="text-muted-foreground">{f.label}: </span>
                {f.value}
              </p>
            ))}
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <Button onClick={() => onAnswer('approve')}>
          <Check aria-hidden /> Yes
        </Button>
        <Button onClick={() => onAnswer('reject')}>
          <X aria-hidden /> No
        </Button>
      </div>
    </article>
  )
}
