import type { Meta, StoryObj } from '@storybook/react-vite'
import { reviewEmpty, reviewError } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Review',
  render: () => <AppAt route="/review" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Sure: Story = {}
export const ToCheck: Story = { render: () => <AppAt route="/review?queue=check" /> }
export const Phone: Story = { render: () => <AppAt route="/review?queue=check" />, tags: ['visual-phone'] }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(reviewEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(reviewError) }
