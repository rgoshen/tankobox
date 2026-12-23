/** Clicks, taps and swipes on the page. A drag is none of them. */
import { type MouseEvent, type PointerEvent, useRef } from 'react'

// How far a pointer may wander and still have clicked, and how far a finger goes to swipe.
const SLOP = 8
const SWIPE = 50

export type Place = 'left' | 'middle' | 'right'

interface Options {
  onTap: (place: Place) => void
  /** ``left`` is a finger drawn leftwards. */
  onSwipe: (towards: 'left' | 'right') => void
  /** Unset where a finger moves the page instead. */
  swipes: boolean
  /** A mouse drawn across the page with its button down, by this much since the last time. */
  onDrag: (dx: number, dy: number) => void
}

interface Gesture {
  id: number
  x: number
  y: number
  moved: boolean
  /** Where a drag of the mouse has got to. */
  last: [number, number]
  /** A second finger came down: a pinch, which is the browser's. */
  pinch: boolean
}

export function useGestures({ onTap, onSwipe, onDrag, swipes }: Options) {
  const gesture = useRef<Gesture>(undefined)

  const at = (event: PointerEvent) => {
    const now = gesture.current
    if (!now || now.id !== event.pointerId) return
    const dx = event.clientX - now.x
    const dy = event.clientY - now.y
    if (Math.hypot(dx, dy) > SLOP) now.moved = true
    return { now, dx, dy }
  }

  return {
    onPointerDown: (event: PointerEvent) => {
      if (event.button > 0) return
      if (event.isPrimary === false) {
        if (gesture.current) gesture.current.pinch = true
        return
      }
      const { pointerId: id, clientX: x, clientY: y } = event
      gesture.current = { id, x, y, moved: false, last: [x, y], pinch: false }
    },
    onPointerMove: (event: PointerEvent) => {
      const found = at(event)
      if (!found?.now.moved || event.pointerType !== 'mouse' || !(event.buttons & 1)) return
      // So that the drag goes on outside the window.
      event.currentTarget.setPointerCapture?.(event.pointerId)
      const [x, y] = found.now.last
      found.now.last = [event.clientX, event.clientY]
      onDrag(event.clientX - x, event.clientY - y)
    },
    onPointerUp: (event: PointerEvent) => {
      const found = at(event)
      if (!found || !swipes || found.now.pinch || event.pointerType === 'mouse') return
      const { dx, dy } = found
      if (Math.abs(dx) > SWIPE && Math.abs(dx) > 1.5 * Math.abs(dy)) {
        onSwipe(dx < 0 ? 'left' : 'right')
      }
    },
    // The browser has taken the finger to scroll or zoom with.
    onPointerCancel: () => {
      if (gesture.current) gesture.current.moved = true
    },
    onClick: (event: MouseEvent) => {
      const { moved, pinch } = gesture.current ?? {}
      if (moved || pinch || (event.target as Element).closest('button, a')) return
      // Of what is on screen, which is not all of the page once it has been pinched larger.
      const seen = window.visualViewport
      const share = (event.clientX - (seen?.offsetLeft ?? 0)) / (seen?.width || window.innerWidth)
      onTap(share < 1 / 3 ? 'left' : share > 2 / 3 ? 'right' : 'middle')
    },
  }
}
