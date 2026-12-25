import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { type RouterHistory, RouterProvider } from '@tanstack/react-router'

import { setUnauthorizedHandler } from './api'
import { createAppRouter } from './router'

/** The whole app. Tests pass a history of their own; the browser uses its address bar. */
export function createApp({ history }: { history?: RouterHistory } = {}) {
  const queryClient = new QueryClient({
    defaultOptions: {
      // api() already retries what is safe to retry. The server is often on this machine or
      // this network, so what the browser thinks about being online says nothing.
      queries: { retry: false, refetchOnWindowFocus: false, networkMode: 'always' },
      mutations: { networkMode: 'always' },
    },
  })
  const router = createAppRouter(queryClient, history)

  setUnauthorizedHandler(() => {
    const { pathname, href } = router.history.location
    if (pathname === '/login' || pathname === '/setup') return
    // So that nothing read while signed in is taken as still true.
    queryClient.removeQueries({ queryKey: ['me'] })
    void router.navigate({ to: '/login', search: { from: href } }).then(() => {
      queryClient.removeQueries()
    })
  })

  const element = (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
  return { element, queryClient, router }
}
