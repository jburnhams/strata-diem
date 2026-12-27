// The one question: "What happened, and when?" One form for a new entry (/new?date=) and for changing
// one (/entries/:id/edit). No times means all day. There is no recurrence: this records what happened.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import {
  AsyncButton,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  Input,
  NativeSelect,
  PageHeader,
  Skeleton,
  Textarea,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, type Entry, keys, type Kind, kinds } from '../api'
import { isDay, today } from '../dates'

export function EntryFormScreen() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const date = params.get('date') ?? ''
  return id === undefined ? <EntryForm date={isDay(date) ? date : today()} /> : <Editing id={Number(id)} />
}

function Editing({ id }: { id: number }) {
  const load = useLoad({ queryKey: keys.entry(id), queryFn: () => api.get('/api/entries/{entry_id}', { path: { entry_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<Skeleton className="h-96 w-full max-w-xl" />}
      empty={<EmptyState title="No entry">There is nothing here.</EmptyState>}
    >
      {e => <EntryForm date={e.date} entry={e} />}
    </DataView>
  )
}

function EntryForm({ date, entry }: { date: string; entry?: Entry }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [v, setV] = useState({
    title: entry?.title ?? '',
    kind: entry?.kind ?? ('appointment' as Kind),
    date,
    start: entry?.start ?? '',
    end_date: entry?.end_date ?? '',
    end: entry?.end ?? '',
    place: entry?.place ?? '',
    notes: entry?.notes ?? '',
  })
  const set = (field: keyof typeof v) => (e: { target: { value: string } }) => setV(old => ({ ...old, [field]: e.target.value }))

  const save = useAsyncAction(
    async () => {
      const json = {
        title: v.title.trim(),
        kind: v.kind,
        date: v.date,
        start: v.start || null,
        end_date: v.end_date || null,
        end: v.end || null,
        place: v.place.trim() || null,
        notes: v.notes.trim() || null,
      }
      const saved = entry
        ? await api.put('/api/entries/{entry_id}', { path: { entry_id: entry.id }, json })
        : await api.post('/api/entries', { json })
      await queryClient.invalidateQueries({ queryKey: keys.entries })
      await navigate(`/entries/${saved.id}`)
    },
    {
      validate: () => ({
        title: v.title.trim() ? undefined : 'Give the entry a title.',
        date: isDay(v.date) ? undefined : 'Choose a date.',
        end: v.end && !v.start ? 'Give a start time as well, or neither for all day.' : undefined,
      }),
    },
  )
  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void save.run()
  }

  return (
    <>
      <PageHeader title={entry ? 'Edit entry' : 'New entry'} />
      <form onSubmit={onSubmit} noValidate className="grid max-w-xl gap-4 sm:grid-cols-2">
        <Field label="Title" error={save.fieldErrors.title} className="sm:col-span-2">
          <Input value={v.title} onChange={set('title')} autoComplete="off" />
        </Field>
        <Field label="Type">
          <NativeSelect value={v.kind} onChange={set('kind')}>
            {Object.entries(kinds).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Place">
          <Input value={v.place} onChange={set('place')} autoComplete="off" />
        </Field>
        <Field label="Date" error={save.fieldErrors.date}>
          <Input type="date" value={v.date} onChange={set('date')} />
        </Field>
        <Field label="Start time" hint="Leave empty for all day.">
          <Input type="time" value={v.start} onChange={set('start')} />
        </Field>
        <Field label="End date" hint="Only if it ran past the first day.">
          <Input type="date" value={v.end_date} onChange={set('end_date')} />
        </Field>
        <Field label="End time" error={save.fieldErrors.end}>
          <Input type="time" value={v.end} onChange={set('end')} />
        </Field>
        <Field label="Notes" className="sm:col-span-2">
          <Textarea value={v.notes} onChange={set('notes')} />
        </Field>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <AsyncButton
            type="submit"
            variant="default"
            phase={save.phase}
            error={save.error}
            labels={{ idle: 'Save entry', pending: 'Saving…', done: 'Saved' }}
          />
          <ButtonLink to={entry ? `/entries/${entry.id}` : `/?month=${date.slice(0, 7)}&day=${date}`}>Cancel</ButtonLink>
          {save.phase === 'error' && <p className="type-body-sm text-danger">{save.error} Nothing was saved.</p>}
        </div>
      </form>
    </>
  )
}
