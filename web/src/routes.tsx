// The app's route tree, in its own module so the app (main.tsx), the jsdom tests and the stories
// build their routers from the same objects. The month and chosen day live in the URL (?month=&day=).
import type { RouteObject } from 'react-router'
import { CalendarScreen } from './screens/CalendarScreen'
import { EntryFormScreen } from './screens/EntryFormScreen'
import { EntryScreen } from './screens/EntryScreen'
import { InboxScreen } from './screens/InboxScreen'
import { Layout } from './screens/Layout'
import { NotFoundScreen } from './screens/NotFoundScreen'
import { ReviewScreen } from './screens/ReviewScreen'
import { SettingsScreen } from './screens/SettingsScreen'
import { SystemScreen } from './screens/SystemScreen'

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <CalendarScreen /> },
      { path: 'inbox', element: <InboxScreen /> },
      { path: 'review', element: <ReviewScreen /> },
      { path: 'new', element: <EntryFormScreen /> },
      { path: 'entries/:id', element: <EntryScreen /> },
      { path: 'entries/:id/edit', element: <EntryFormScreen /> },
      { path: 'system', element: <SystemScreen /> },
      { path: 'settings', element: <SettingsScreen /> },
      { path: '*', element: <NotFoundScreen /> },
    ],
  },
]
