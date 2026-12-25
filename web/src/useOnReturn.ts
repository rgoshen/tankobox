/** For a page that another tab can leave behind, such as the setup or login page. */
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useRef } from 'react'

import { meQuery, setupQuery } from './queries'

/** How long a check may take before it is given up. */
export const CHECK_LIMIT_MS = 10_000

/**
 * Runs `check` when the person comes back to the page: its tab is shown again, or its window
 * gets the focus. One at a time; a return during a check is looked into once that one is done.
 * A check that fails, or takes too long, changes nothing: the next return asks again.
 * `stillHere` is false once the page has been left or the check given up, after which `check`
 * should do nothing.
 */
export function useOnReturn(check: (stillHere: () => boolean) => Promise<void>): void {
  const queryClient = useQueryClient()
  const running = useRef(false)
  const returned = useRef(false)

  // A request that never settles would be handed to the next check, so it is cancelled.
  const giveUp = () => {
    for (const { queryKey } of [setupQuery, meQuery]) {
      void queryClient.cancelQueries({ queryKey, exact: true })
    }
  }

  const run = useEffectEvent(async (stillHere: () => boolean) => {
    returned.current = true
    if (running.current) return
    running.current = true
    while (returned.current && stillHere()) {
      returned.current = false
      let late = false
      const limit = setTimeout(() => {
        late = true
        giveUp()
      }, CHECK_LIMIT_MS)
      await check(() => !late && stillHere()).catch(() => {})
      clearTimeout(limit)
    }
    running.current = false
  })

  useEffect(() => {
    let here = true
    const back = () => {
      if (document.visibilityState === 'visible') void run(() => here)
    }
    window.addEventListener('focus', back)
    document.addEventListener('visibilitychange', back)
    return () => {
      here = false
      window.removeEventListener('focus', back)
      document.removeEventListener('visibilitychange', back)
    }
  }, [])
}
