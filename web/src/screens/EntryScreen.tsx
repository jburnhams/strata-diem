// The one question: "Did this happen, and how do I know?" The status says how sure; each source says
// what it shows (when, where, who) with a link back to it. "Confirm" is your own say-so, for what no
// source can show.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import {
  AsyncButton,
  Button,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  Input,
  NativeSelect,
  PageHeader,
  RowAction,
  Skeleton,
  Status,
  TextLink,
  UndoBar,
  useAsyncAction,
  useLoad,
  useUndoable,
} from 'strata-react'
import { api, type Entry, type Evidence, keys, kinds, type Source, sources, statuses } from '../api'
import { dayName, timeRange } from '../dates'

/** Why the entry has its status, matching the server's rule (diary.status). */
export function explain(e: Entry): string {
  if (e.status === 'future') return 'It has not started yet.'
  if (e.confirmed_by_hand) return 'You said it happened.'
  if (e.proposed) return 'Put together from your data and not yet looked at.'
  if (e.status === 'confirmed') return 'A photo or your location history agrees with another source.'
  return 'Nothing yet shows you were there as well as one other source. You may not have gone.'
}

export function EntryScreen() {
  const id = Number(useParams().id)
  const load = useLoad({
    queryKey: keys.entry(id),
    queryFn: () => api.get('/api/entries/{entry_id}', { path: { entry_id: id } }),
  })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<Skeleton className="h-48 w-full max-w-xl" />}
      empty={<EmptyState title="No entry">There is nothing here.</EmptyState>}
    >
      {e => <Detail entry={e} />}
    </DataView>
  )
}

function Detail({ entry }: { entry: Entry }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const undoable = useUndoable()
  const path = { entry_id: entry.id }
  const refresh = () => queryClient.invalidateQueries({ queryKey: keys.entries })

  const confirm = useAsyncAction(async () => {
    await api.put('/api/entries/{entry_id}/confirmation', { path, json: { confirmed: !entry.confirmed_by_hand } })
    await refresh()
  })
  const remove = useAsyncAction(async () => {
    await api.delete('/api/entries/{entry_id}', { path })
    queryClient.removeQueries({ queryKey: keys.entry(entry.id) })
    await navigate(`/?month=${entry.date.slice(0, 7)}&day=${entry.date}`)
    await refresh()
  })
  const [asked, setAsked] = useState(false)

  const detach = (v: Evidence) =>
    undoable.schedule({
      id: String(v.id),
      ids: [String(v.id)],
      message: `Removed “${v.title}”.`,
      failure: `“${v.title}” is back: removing it did not go through.`,
      commit: async () => {
        await api.delete('/api/entries/{entry_id}/evidence/{evidence_id}', { path: { ...path, evidence_id: v.id } })
        await refresh()
      },
    })
  const shown = entry.evidence.filter(v => !undoable.isRemoved(String(v.id)))
  const when =
    entry.end_date && entry.end_date !== entry.date ? `${dayName(entry.date)} to ${dayName(entry.end_date)}` : dayName(entry.date)

  return (
    <>
      <PageHeader
        title={entry.title}
        scope={[kinds[entry.kind], when, timeRange(entry.start, entry.end), entry.place].filter(Boolean).join(' · ')}
        finding={{ text: explain(entry) }}
        actions={
          <>
            <ButtonLink to={`/?month=${entry.date.slice(0, 7)}&day=${entry.date}`}>Back to calendar</ButtonLink>
            <ButtonLink to={`/entries/${entry.id}/edit`}>Edit</ButtonLink>
          </>
        }
      />
      <div className="grid max-w-2xl gap-8">
        <div className="flex flex-wrap items-center gap-3">
          <Status tone={statuses[entry.status].tone}>{statuses[entry.status].word}</Status>
          {entry.status !== 'future' && (
            <AsyncButton
              variant="outline"
              onClick={() => void confirm.run()}
              phase={confirm.phase}
              error={confirm.error}
              labels={{
                idle: entry.confirmed_by_hand ? 'Take back confirmation' : 'Confirm it happened',
                pending: 'Saving…',
                done: 'Saved',
              }}
            />
          )}
        </div>
        {entry.notes && <p className="whitespace-pre-wrap">{entry.notes}</p>}

        <section aria-labelledby="sources" className="grid gap-3">
          <h2 id="sources" className="type-heading">
            Sources
          </h2>
          {shown.length === 0 && <p className="type-body-sm text-muted-foreground">Nothing is attached yet.</p>}
          <ul className="grid gap-3">
            {shown.map(v => (
              <li key={v.id} className="flex flex-wrap items-start justify-between gap-3 rounded-surface border border-border p-3">
                <div className="grid gap-1">
                  <p className="type-label">{sources[v.source]}</p>
                  {v.link ? <TextLink href={v.link}>{v.title}</TextLink> : <p>{v.title}</p>}
                  <p className="type-body-sm text-muted-foreground">
                    {[v.seen, v.place, v.lat !== null && v.lon !== null ? `${v.lat}, ${v.lon}` : null, v.people.join(', ')]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                  {v.facts.length > 0 && (
                    <dl className="type-body-sm grid gap-1">
                      {v.facts.map(f => (
                        <div key={f.label}>
                          <dt className="text-muted-foreground">{f.label}</dt>
                          <dd className="whitespace-pre-wrap break-words">{f.value}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </div>
                <RowAction label="Remove" subject={v.title} onClick={() => detach(v)} />
              </li>
            ))}
          </ul>
          <AddSource entry={entry} />
        </section>

        <div className="flex flex-wrap items-center gap-3">
          {asked ? (
            <>
              <p className="type-body-sm">Delete this entry and its sources? This cannot be undone.</p>
              <Button variant="destructive" onClick={() => void remove.run()}>
                Delete entry
              </Button>
              <Button onClick={() => setAsked(false)}>Keep it</Button>
            </>
          ) : (
            <Button variant="ghost" onClick={() => setAsked(true)}>
              Delete…
            </Button>
          )}
          {remove.phase === 'error' && <p className="type-body-sm text-danger">{remove.error} The entry was not deleted.</p>}
        </div>
      </div>
      <UndoBar undoable={undoable} />
    </>
  )
}

/** Attach a source by hand. Importers will do this from each service once they exist. */
function AddSource({ entry }: { entry: Entry }) {
  const queryClient = useQueryClient()
  const [source, setSource] = useState<Source>('google_calendar')
  const [title, setTitle] = useState('')
  const [link, setLink] = useState('')
  const add = useAsyncAction(
    async () => {
      await api.post('/api/entries/{entry_id}/evidence', {
        path: { entry_id: entry.id },
        json: { source, title: title.trim(), link: link.trim() || null, people: [] },
      })
      setTitle('')
      setLink('')
      await queryClient.invalidateQueries({ queryKey: keys.entries })
    },
    { validate: () => ({ title: title.trim() ? undefined : 'Say what the source shows.' }) },
  )
  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void add.run()
  }
  return (
    <form onSubmit={onSubmit} noValidate className="grid gap-4 sm:grid-cols-2">
      <Field label="Source">
        <NativeSelect value={source} onChange={e => setSource(e.target.value as Source)}>
          {Object.entries(sources).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field label="What it shows" error={add.fieldErrors.title}>
        <Input
          value={title}
          onChange={e => {
            setTitle(e.target.value)
            add.clearFieldError('title')
          }}
        />
      </Field>
      <Field label="Link" hint="Optional web address back to it." className="sm:col-span-2">
        <Input type="url" value={link} onChange={e => setLink(e.target.value)} />
      </Field>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <AsyncButton
          type="submit"
          variant="default"
          phase={add.phase}
          error={add.error}
          labels={{ idle: 'Add source', pending: 'Adding…', done: 'Added' }}
        />
        {add.phase === 'error' && <p className="type-body-sm text-danger">{add.error} Nothing was added.</p>}
      </div>
    </form>
  )
}
