/** Full screen, where the browser has it. An iPhone has none for a page. */
import { useEffect, useRef, useSyncExternalStore } from 'react'

// A browser that leaves full screen on Escape may still pass the key on, a moment later.
const SAME_PRESS_MS = 500

const listen = (changed: () => void) => {
  document.addEventListener('fullscreenchange', changed)
  return () => document.removeEventListener('fullscreenchange', changed)
}

const leave = () => {
  if (document.fullscreenElement) void document.exitFullscreen().catch(() => {})
}

export function useFullscreen() {
  const on = useSyncExternalStore(listen, () => !!document.fullscreenElement)
  const supported = !!document.fullscreenEnabled
  const leftAt = useRef(-Infinity)

  useEffect(() => {
    const onChange = () => {
      if (!document.fullscreenElement) leftAt.current = performance.now()
    }
    const stop = listen(onChange)
    // The rest of the app is not read in full screen.
    return () => {
      stop()
      leave()
    }
  }, [])

  return {
    supported,
    on,
    toggle: () => {
      if (document.fullscreenElement) leave()
      else void document.documentElement.requestFullscreen().catch(() => {})
    },
    /** Takes an Escape that is for full screen, and says whether it was. */
    escape: () => {
      if (!document.fullscreenElement) return performance.now() - leftAt.current < SAME_PRESS_MS
      leave()
      return true
    },
  }
}
