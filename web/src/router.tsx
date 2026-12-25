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
import { LoadFailed, Loading, NotFound } from './components/Page'
import { Shell } from './components/Shell'
import { meQuery, setupQuery } from './queries'
import { AddLibrary } from './routes/add'
import { Comic } from './routes/comic'
import { Libraries } from './routes/library'
import { Login } from './routes/login'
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

/** Every page that needs a session, with the header and the live updates. */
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
  component: Shell,
})

const librariesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/',
  component: Libraries,
})

const addRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/add',
  component: AddLibrary,
})

const comicRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/comics/$comicId',
  component: Comic,
})

const routeTree = rootRoute.addChildren([
  setupRoute,
  loginRoute,
  appRoute.addChildren([librariesRoute, addRoute, comicRoute]),
])

export function createAppRouter(queryClient: QueryClient, history?: RouterHistory) {
  return createRouter({
    routeTree,
    history,
    context: { queryClient },
    defaultPendingComponent: Loading,
    defaultErrorComponent: LoadFailed,
    defaultNotFoundComponent: NotFound,
  })
}

declare module '@tanstack/react-router' {
  interface Register {
    router: ReturnType<typeof createAppRouter>
  }
}
