import type { Meta, StoryObj } from '@storybook/react-vite'
import { entriesEmpty, entriesError, entriesLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

// The month and day are in the URL, so the screenshots do not depend on today's date.
const route = '/?month=2026-11&day=2026-11-06'

const meta = {
  title: 'Screens/Calendar',
  render: () => <AppAt route={route} />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(entriesLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(entriesEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(entriesError) }
export const Phone: Story = { tags: ['visual-phone'] }
export const Inbox: Story = { render: () => <AppAt route="/inbox?month=2026-11" /> }
export const Entry: Story = { render: () => <AppAt route="/entries/1" /> }
export const NewEntry: Story = { render: () => <AppAt route="/new?date=2026-11-06" /> }
