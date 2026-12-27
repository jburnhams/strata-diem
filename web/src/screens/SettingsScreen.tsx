// The one question: "Where is my day cut, and how does the app look?" Two tabs whose choice lives in the URL.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import {
  AsyncButton,
  ColorSchemeChoice,
  DataView,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Skeleton,
  Tabs,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, keys, type Settings } from '../api'

const tabs = [
  { value: 'general', label: 'General' },
  { value: 'appearance', label: 'Appearance' },
]

export function SettingsScreen() {
  return (
    <>
      <PageHeader title="Settings" scope="Saved on this computer, for every browser that opens the app" />
      <Tabs param="tab" items={tabs} label="Settings">
        {tab => (tab === 'appearance' ? <Appearance /> : <General />)}
      </Tabs>
    </>
  )
}

function General() {
  const load = useLoad({ queryKey: keys.settings, queryFn: () => api.get('/api/settings') })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<FormSkeleton />}
      empty={<EmptyState title="No settings">The server sent none.</EmptyState>}
    >
      {s => <SettingsForm current={s} />}
    </DataView>
  )
}

/** Mirrors the form: the zone field with its hint, then the button. */
function FormSkeleton() {
  return (
    <div className="grid max-w-xl gap-6" aria-hidden>
      <div className="grid gap-1.5">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-(--control-h) w-full" />
        <Skeleton className="h-4 w-3/4" />
      </div>
      <Skeleton className="h-(--control-h) w-32" />
    </div>
  )
}

export function SettingsForm({ current }: { current: Settings }) {
  const queryClient = useQueryClient()
  const [timezone, setTimezone] = useState(current.timezone)

  const save = useAsyncAction(
    async () => {
      await api.put('/api/settings', { json: { timezone: timezone.trim() } })
      // Days and times are worked out from the zone, so everything reads again.
      await queryClient.invalidateQueries()
    },
    { validate: () => ({ timezone: timezone.trim() ? undefined : 'Enter a time zone, such as Europe/London.' }) },
  )

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void save.run()
  }

  return (
    <form onSubmit={onSubmit} noValidate className="grid max-w-xl gap-6">
      <Field label="Time zone" hint="Where a day is cut, and what a typed time means." error={save.fieldErrors.timezone}>
        <Input
          value={timezone}
          onChange={e => {
            setTimezone(e.target.value)
            save.clearFieldError('timezone')
          }}
          autoComplete="off"
        />
      </Field>
      <div className="flex flex-wrap items-center gap-3">
        <AsyncButton
          type="submit"
          variant="default"
          phase={save.phase}
          error={save.error}
          labels={{ idle: 'Save settings', pending: 'Saving…', done: 'Saved' }}
        />
        {save.phase === 'error' && <p className="type-body-sm text-danger">{save.error} The settings were not changed.</p>}
      </div>
    </form>
  )
}

function Appearance() {
  return (
    <div className="grid max-w-xl gap-3">
      <ColorSchemeChoice legend="Colour scheme" />
      <p className="type-body-sm text-muted-foreground">Kept in this browser only.</p>
    </div>
  )
}
