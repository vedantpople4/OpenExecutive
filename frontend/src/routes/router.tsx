import { Suspense, type ReactNode } from 'react'
import { createBrowserRouter } from 'react-router-dom'
import { AppShell } from './AppShell'
import { NotFoundPage } from './NotFoundPage'
import { RouteError } from './RouteError'
import { RequireSignedIn, RequireSignedOut } from './authGates'
import { ChatPage } from '../features/chat/ChatPage'
import { AccountPage, ComparePage, LoginPage, RegisterDashboardPage } from './lazyRoutes'

/** Both lazy routes show their own loading state once mounted; this only covers the chunk
 * fetch itself, which is a local request on a warm cache and near-invisible. */
function lazyRoute(element: ReactNode) {
  return <Suspense fallback={<p className="route-loading">Loading...</p>}>{element}</Suspense>
}

export const router = createBrowserRouter([
  // Outside AppShell: a signed-out visitor gets a bare page, no sidebar chrome that would
  // try to fetch a decision history it isn't authenticated to see.
  {
    element: <RequireSignedOut />,
    errorElement: <RouteError />,
    children: [{ path: '/login', element: lazyRoute(<LoginPage />) }],
  },
  {
    element: <RequireSignedIn />,
    errorElement: <RouteError />,
    children: [
      {
        element: <AppShell />,
        children: [
          {
            // Pathless so a page that throws is replaced inside the shell, keeping the sidebar.
            errorElement: <RouteError />,
            children: [
              { path: '/', element: <ChatPage /> },
              { path: '/chat/:runId', element: <ChatPage /> },
              { path: '/compare', element: lazyRoute(<ComparePage />) },
              { path: '/compare/:oldId/:newId', element: lazyRoute(<ComparePage />) },
              { path: '/dashboard', element: lazyRoute(<RegisterDashboardPage />) },
              { path: '/account', element: lazyRoute(<AccountPage />) },
              { path: '*', element: <NotFoundPage /> },
            ],
          },
        ],
      },
    ],
  },
])
