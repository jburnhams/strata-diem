import { describe, expect, it } from 'vite-plus/test'
import { mock, reviewEmpty } from '../../src/mocks/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

describe('Review', () => {
  it('approves many sure ones at once, after a moment to undo', async () => {
    const { user, unmount } = openApp('/review')
    await user.click(await screen.findByRole('checkbox', { name: 'Select all 2 shown' }))
    await user.click(screen.getByRole('button', { name: 'Approve 2' }))
    expect(screen.queryByRole('link', { name: 'Open studios' })).not.toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Undo' }))
    expect(await screen.findByRole('link', { name: 'Open studios' })).toBeInTheDocument()
    expect(mock.answered).toEqual([])
    await user.click(screen.getByRole('checkbox', { name: /Choose Open studios/ }))
    await user.click(screen.getByRole('button', { name: 'Reject 1' }))
    unmount() // leaving is not Undo: it is sent
    await waitFor(() => expect(mock.answered).toEqual([{ answer: 'reject', ids: [22] }]))
  })

  it('shows the doubtful ones with what says so, and filters by year', async () => {
    const { user, router, unmount } = openApp('/review')
    await user.click(await screen.findByRole('radio', { name: 'To check' }))
    expect(await screen.findByText('agreed: Re: Boiler')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Re: Boiler' })).toHaveAttribute('href', 'https://mail.example.com/boiler')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Year' }), '2026')
    expect(router.state.location.search).toContain('year=2026')
    await user.click(await screen.findByRole('button', { name: 'Yes, it happened' }))
    unmount()
    await waitFor(() => expect(mock.answered).toEqual([{ answer: 'approve', ids: [23] }]))
  })

  it('ticks and unticks one or all', async () => {
    const { user } = openApp('/review')
    const all = await screen.findByRole('checkbox', { name: 'Select all 2 shown' })
    const one = screen.getByRole('checkbox', { name: /Choose Open studios/ })
    await user.click(one)
    expect(screen.getByRole('button', { name: 'Approve 1' })).toBeInTheDocument()
    await user.click(one)
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    await user.click(all)
    await user.click(all)
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    await user.click(all)
    await user.click(screen.getByRole('button', { name: /Clear/ }))
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
  })

  it('pages through a long queue', async () => {
    const [first] = mock.proposals
    mock.proposals = Array.from({ length: 120 }, (_, n) => ({ ...first, entry: { ...first.entry, id: 100 + n } }))
    const { user, router } = openApp('/review')
    await user.click(await screen.findByRole('button', { name: 'Older' }))
    expect(router.state.location.search).toBe('?page=2')
    await user.click(await screen.findByRole('button', { name: 'Newer' }))
    expect(router.state.location.search).toBe('')
  })

  it('turns one down from its card', async () => {
    const { user, unmount } = openApp('/review?queue=check')
    await user.click(await screen.findByRole('button', { name: 'No' }))
    unmount()
    await waitFor(() => expect(mock.answered).toEqual([{ answer: 'reject', ids: [23] }]))
  })

  it('says when there is nothing left', async () => {
    server.use(reviewEmpty)
    openApp('/review')
    expect(await screen.findByText('Nothing to review')).toBeInTheDocument()
  })
})
