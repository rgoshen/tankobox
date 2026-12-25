/** A comic's cover, drawn over a plain placeholder. It is never a broken image.
 *
 * Asking for a cover the server has not drawn yet queues a job for it, so only a cover that
 * stays in view for a moment is asked for, and those of the rows just out of view once the
 * scrolling has stopped. While the server draws it, the answer is a 202 with
 * no picture, which an <img> can only take for an error: it is asked for again after ever
 * longer waits.
 */
import { useEffect, useRef, useState } from 'react'

import { queueCover } from './coverQueue'

const DWELL_MS = 120
// For a cell drawn just out of view: long enough that it is not reached during a flick.
const AHEAD_MS = 600
const RETRY_SECONDS = [1, 2, 4, 8, 16, 30]

// These are in the browser's cache, so showing one again costs the server nothing.
const loaded = new Set<string>()

interface Props {
  /** None for a comic that has no cover yet. Key the component by it. */
  src: string | null
  /** Shown if there is no picture. It is decoration here: say it in text as well. */
  title: string
  onScreen?: boolean
  /** Unset for a cell drawn far from the view, which asks for nothing. */
  near?: boolean
  /** Unset where no picture will come later, as with a comic whose file is gone. */
  retry?: boolean
}

export function Cover({ src, title, onScreen = true, near = true, retry = true }: Props) {
  const image = useRef<HTMLImageElement>(null)
  const release = useRef<() => void>(undefined)
  const inView = useRef(onScreen)
  const [tries, setTries] = useState(0)
  // Whether the cell has stayed where it is for long enough to be worth asking for.
  const [settled, setSettled] = useState(() => !!src && loaded.has(src))
  const [state, setState] = useState<'waiting' | 'shown' | 'failed'>(src ? 'waiting' : 'failed')

  useEffect(() => {
    inView.current = onScreen
  }, [onScreen])

  useEffect(() => {
    // Far from view, no time counts.
    if (!src || settled || !near) return
    const timer = setTimeout(() => setSettled(true), onScreen ? DWELL_MS : AHEAD_MS)
    return () => clearTimeout(timer)
  }, [src, settled, near, onScreen])

  useEffect(() => {
    const img = image.current
    if (!src || !img || !near || !settled || img.hasAttribute('src')) return
    const ask = () => {
      release.current = queueCover(
        () => inView.current,
        () => img.setAttribute('src', src),
      )
    }
    let timer: ReturnType<typeof setTimeout> | undefined
    if (tries) timer = setTimeout(ask, RETRY_SECONDS[tries - 1]! * 1000)
    else ask()
    return () => {
      clearTimeout(timer)
      release.current?.()
      // Stops a load that is still going, so that it holds up no other.
      if (!loaded.has(src)) img.removeAttribute('src')
    }
  }, [src, tries, near, settled])

  return (
    <span className="cover">
      {state === 'failed' ? (
        <span className="cover-title" aria-hidden="true">
          {title}
        </span>
      ) : (
        <img
          ref={image}
          alt=""
          draggable={false}
          decoding="async"
          className={state === 'shown' ? undefined : 'unseen'}
          onLoad={() => {
            release.current?.()
            loaded.add(src!)
            setState('shown')
          }}
          onError={(event) => {
            release.current?.()
            event.currentTarget.removeAttribute('src')
            if (retry && tries < RETRY_SECONDS.length) setTries(tries + 1)
            else setState('failed')
          }}
        />
      )}
    </span>
  )
}
