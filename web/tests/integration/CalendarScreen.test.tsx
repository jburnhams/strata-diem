import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vite-plus/test'
import { today } from '../../src/dates'
import { entriesError, saveEntryFails } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { mock, server } from '../utils/server'

describe('Calendar', () => {
  it('shows the month, reads the chosen day and moves between months', async () => {
    const { user, router } = openApp('/?month=2026-11&day=2026-11-06')
    expect(await screen.findByText(/1 confirmed, 2 possible, 1 still to come\./)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'The theatre' })).toHaveAttribute('href', '/entries/1')
    expect(screen.getByRole('link', { name: 'Add entry' })).toHaveAttribute('href', '/new?date=2026-11-06')
    await user.click(screen.getByRole('option', { name: /Dentist \(possible\)/ }))
    expect(router.state.location.search).toBe('?month=2026-11&day=2026-11-09')
    expect(screen.getByRole('link', { name: 'Dentist' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next month' }))
    expect(await screen.findByText('Nothing recorded this month.')).toBeInTheDocument()
    expect(router.state.location.search).toBe('?month=2026-12')
    await user.click(screen.getByRole('button', { name: 'Previous month' }))
    await user.click(screen.getByRole('button', { name: 'Today' }))
    expect(router.state.location.search).toMatch(/day=/)
  })

  it('opens on the month of a linked day, and says when an entry has no sources', async () => {
    mock.entries[1].evidence = []
    openApp('/?day=2026-11-09')
    expect(await screen.findByText(/No sources yet/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'November 2026' })).toBeInTheDocument()
  })

  it('counts nothing still to come when there is none', async () => {
    mock.entries = mock.entries.slice(0, 1)
    openApp('/?month=2026-11')
    expect(await screen.findByText(/1 confirmed, 0 possible\.$/)).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(entriesError)
    openApp('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})

describe('An entry', () => {
  it('shows what says it happened, with a link back', async () => {
    openApp('/entries/1')
    expect(await screen.findByRole('heading', { level: 1, name: 'The theatre' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Your tickets for Friday' })).toHaveAttribute('href', 'https://mail.example.com/tickets')
    expect(screen.getByText(/19:12 to 22:14/)).toBeInTheDocument()
  })

  it('takes a confirmation, another source and the removal of one', async () => {
    const { user } = openApp('/entries/2')
    await user.click(await screen.findByRole('button', { name: 'Confirm it happened' }))
    expect(await screen.findByRole('button', { name: /Take back confirmation|Saved/ })).toBeInTheDocument()
    expect(mock.entries[1].confirmed_by_hand).toBe(true)

    await user.click(screen.getByRole('button', { name: 'Add source' }))
    expect(screen.getByRole('textbox', { name: 'What it shows' })).toBeInvalid()
    await user.selectOptions(screen.getByRole('combobox', { name: 'Source' }), 'gmail')
    await user.type(screen.getByRole('textbox', { name: 'What it shows' }), 'Reminder email')
    await user.click(screen.getByRole('button', { name: 'Add source' }))
    expect(await screen.findByRole('button', { name: 'Remove Reminder email' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Remove Reminder email' }))
    expect(screen.queryByRole('button', { name: 'Remove Reminder email' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    expect(screen.getByRole('button', { name: 'Remove Reminder email' })).toBeInTheDocument()

    await user.type(screen.getByRole('textbox', { name: 'Link' }), 'ftp://example.com')
    await user.type(screen.getByRole('textbox', { name: 'What it shows' }), 'A file')
    await user.click(screen.getByRole('button', { name: /^(Add source|Added)$/ }))
    expect(await screen.findByText(/Nothing was added\./)).toBeInTheDocument()
  })

  it('commits a removal when the screen is left', async () => {
    const { user, router } = openApp('/entries/2')
    await user.click(await screen.findByRole('button', { name: 'Remove Dentist check-up' }))
    await router.navigate('/system')
    await waitFor(() => expect(mock.entries[1].evidence).toEqual([]))
  })

  it('shows a span of days, notes and where and who a source saw', async () => {
    mock.entries[2].notes = 'Windy'
    openApp('/entries/3')
    expect(await screen.findByText('Windy')).toBeInTheDocument()
    expect(screen.getByText('14:05 · 51.5, -0.1 · Ada')).toBeInTheDocument()
  })

  it('says when an entry could not be deleted', async () => {
    server.use(http.delete('*/api/entries/:id', () => new HttpResponse(null, { status: 503 })))
    const { user } = openApp('/entries/4')
    await user.click(await screen.findByRole('button', { name: 'Delete…' }))
    await user.click(screen.getByRole('button', { name: 'Delete entry' }))
    expect(await screen.findByText(/The entry was not deleted\./)).toBeInTheDocument()
  })

  it('is deleted only after asking', async () => {
    const { user, router } = openApp('/entries/2')
    await user.click(await screen.findByRole('button', { name: 'Delete…' }))
    await user.click(screen.getByRole('button', { name: 'Keep it' }))
    await user.click(screen.getByRole('button', { name: 'Delete…' }))
    await user.click(screen.getByRole('button', { name: 'Delete entry' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(mock.entries.map(e => e.id)).not.toContain(2)
  })
})

describe('The entry form', () => {
  it('asks for a title, then adds the entry and opens it', async () => {
    const { user, router } = openApp('/new?date=2026-11-20')
    await user.click(screen.getByRole('button', { name: 'Save entry' }))
    expect(screen.getByRole('textbox', { name: 'Title' })).toBeInvalid()
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'Picnic')
    await user.click(screen.getByRole('button', { name: 'Save entry' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/entries/5'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Picnic' })).toBeInTheDocument()
  })

  it('edits an entry', async () => {
    const { user, router } = openApp('/entries/1/edit')
    const main = within(await screen.findByRole('main'))
    const title = await main.findByRole('textbox', { name: 'Title' })
    await user.clear(title)
    await user.type(title, 'The play')
    await user.click(screen.getByRole('button', { name: 'Save entry' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/entries/1'))
    expect(mock.entries[0].title).toBe('The play')
  })

  it('defaults to today, and wants a date and a start for an end', async () => {
    const { user } = openApp('/new')
    const date = screen.getByLabelText('Date')
    expect(date).toHaveValue(today())
    await user.clear(date)
    await user.type(screen.getByLabelText('End time'), '10:00')
    await user.click(screen.getByRole('button', { name: 'Save entry' }))
    expect(date).toBeInvalid()
    expect(screen.getByLabelText('End time')).toBeInvalid()
  })

  it('says when saving fails', async () => {
    server.use(saveEntryFails)
    const { user } = openApp('/new?date=2026-11-20')
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'Picnic')
    await user.click(screen.getByRole('button', { name: 'Save entry' }))
    expect(await screen.findByText(/Nothing was saved\./)).toBeInTheDocument()
  })
})
