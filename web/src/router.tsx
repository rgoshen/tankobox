import type { QueryClient } from '@tanstack/react-query'
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  Outlet,
  redirect,
  type RouterHistory,
} from '@tanstack/react-router'

import { ApiError } from './api'
import { readSearch } from './browsing'
import { LoadFailed, Loading, NotFound } from './components/Page'
import { Shell } from './components/Shell'
import { meQuery, setupQuery } from './queries'
import { AddLibrary } from './routes/add'
import { Comic } from './routes/comic'
import { Libraries, LibraryPage } from './routes/library'
import { Login } from './routes/login'
import { Reader } from './routes/reader'
import { Setup } from './routes/setup'

const rootRoute = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: Outlet,
})

const setupNeeded = async (queryClient: QueryClient) =>
  (await queryClient.fetchQuery(setupQuery)).needed

const setupRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/setup',
  beforeLoad: async ({ context }) => {
    if (!(await setupNeeded(context.queryClient))) throw redirect({ to: '/login' })
  },
  component: Setup,
})

export const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/login',
  validateSearch: (search: Record<string, unknown>): { from?: string } =>
    typeof search.from === 'string' ? { from: search.from } : {},
  beforeLoad: async ({ context }) => {
    if (await setupNeeded(context.queryClient)) throw redirect({ to: '/setup' })
  },
  component: Login,
})

/** Every page that needs a session. */
const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: 'app',
  beforeLoad: async ({ context, location }) => {
    try {
      await context.queryClient.ensureQueryData(meQuery)
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error
      if (await setupNeeded(context.queryClient)) throw redirect({ to: '/setup' })
      throw redirect({ to: '/login', search: { from: location.href } })
    }
  },
  component: Outlet,
})

/** Those with the header and the live updates. */
const shellRoute = createRoute({
  getParentRoute: () => appRoute,
  id: 'shell',
  component: Shell,
})

/** A page of its own, without the header. */
const readerRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/comics/$comicId/read',
  component: Reader,
})

const librariesRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: '/',
  component: Libraries,
})

const addRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: '/add',
  component: AddLibrary,
})

const libraryRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: '/libraries/$libraryId',
  validateSearch: readSearch,
  component: LibraryPage,
})

const comicRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: '/comics/$comicId',
  component: Comic,
})

const routeTree = rootRoute.addChildren([
  setupRoute,
  loginRoute,
  appRoute.addChildren([
    shellRoute.addChildren([librariesRoute, addRoute, libraryRoute, comicRoute]),
    readerRoute,
  ]),
])

export function createAppRouter(queryClient: QueryClient, history?: RouterHistory) {
  return createRouter({
    routeTree,
    history,
    context: { queryClient },
    // A new page starts at the top, and one gone back to where it was. A library's grid puts
    // itself back, once it knows how tall it is, so the router leaves that page alone.
    scrollRestoration: ({ location }) => !location.pathname.startsWith('/libraries/'),
    defaultPendingComponent: Loading,
    defaultErrorComponent: LoadFailed,
    defaultNotFoundComponent: NotFound,
  })
}

declare module '@tanstack/react-router' {
  interface HistoryState {
    /** Set on a comic opened from its library, so that going back there can be just that. */
    fromLibrary?: boolean
    /** Set on the reader opened from a comic's page, so that closing it can be just going back. */
    fromComic?: boolean
  }
  interface Register {
    router: ReturnType<typeof createAppRouter>
  }
}
