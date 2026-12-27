import { describe, expect, it } from 'vite-plus/test'
import { importMissing } from '../../src/mocks/handlers'
import { openApp, screen } from '../utils/render'
import { server } from '../utils/server'

describe('Inbox', () => {
  it('lists what the sources said by day and reads the month', async () => {
    const { user, router } = openApp('/inbox?month=2026-11')
    expect(await screen.findAllByRole('link', { name: 'The theatre' })).toHaveLength(2)
    expect(screen.getByText('Set aside')).toBeInTheDocument()
    expect(screen.getByText('Not grouped')).toBeInTheDocument()
    expect(screen.getByText('All day')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Read this month' }))
    expect(await screen.findByText(/3\sthings read, 1 new, 1\sentry proposed\./)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next month' }))
    expect(await screen.findByText('Nothing read yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Previous month' }))
    expect(router.state.location.search).toBe('?month=2026-11')
  })

  it('names the sources the database does not hold', async () => {
    server.use(importMissing)
    const { user } = openApp('/inbox')
    await user.click(await screen.findByRole('button', { name: 'Read this month' }))
    expect(await screen.findByText(/Not in this database: pim\.events, garmin\.daily\./)).toBeInTheDocument()
  })
})
