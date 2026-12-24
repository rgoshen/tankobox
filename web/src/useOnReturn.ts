/** For a page that another tab can leave behind, such as the setup or login page. */
import { useEffect, useEffectEvent, useRef } from 'react'

/**
 * Runs `check` when the person comes back to the page: its tab is shown again, or its window
 * gets the focus. One at a time. A check that fails changes nothing: the next return asks again.
 * `stillHere` is false once the page has been left, after which `check` should do nothing.
 */
export function useOnReturn(check: (stillHere: () => boolean) => Promise<void>): void {
  const running = useRef(false)
  const run = useEffectEvent((stillHere: () => boolean) => {
    if (running.current) return
    running.current = true
    check(stillHere)
      .catch(() => {})
      .finally(() => {
        running.current = false
      })
  })

  useEffect(() => {
    let here = true
    const back = () => {
      if (document.visibilityState === 'visible') run(() => here)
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
