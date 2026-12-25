import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, Outlet, useNavigate } from '@tanstack/react-router'

import { api } from '../api'
import { useEvents } from '../events'
import { dropSavers } from '../reader/useProgress'
import { errorText, strings } from '../strings'

export function Shell() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  useEvents()
  const signOut = useMutation({
    mutationFn: () => api('/api/logout', { method: 'POST' }),
    onSuccess: async () => {
      dropSavers()
      queryClient.removeQueries({ queryKey: ['me'] })
      await navigate({ to: '/login' })
      queryClient.removeQueries()
    },
  })
  return (
    <>
      <header className="bar">
        <Link to="/" className="wordmark">
          {strings.appName}
        </Link>
        <button
          type="button"
          onClick={() => {
            if (!signOut.isPending) signOut.mutate()
          }}
          // Not disabled, which would drop the focus. The same goes for every button that waits.
          aria-disabled={signOut.isPending}
        >
          {strings.signOut}
        </button>
      </header>
      <main className="page">
        {signOut.isError && (
          <p className="error" role="alert">
            {errorText(signOut.error)}
          </p>
        )}
        <Outlet />
      </main>
    </>
  )
}
