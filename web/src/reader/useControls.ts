/** Whether the controls over the page are shown. They go after a while without the mouse or a
 * finger, but never while one of them has the focus or is under the mouse, or while more of
 * them have been asked for. */
import { useCallback, useEffect, useRef, useState } from 'react'

const AFTER_MS = 3000

const inUse = (mouse: boolean) =>
  [...document.querySelectorAll('.reader-bar')].some(
    (bar) =>
      bar.contains(document.activeElement) ||
      bar.hasAttribute('data-open') ||
      // What a finger has tapped stays hovered until something else is.
      (mouse && bar.matches(':hover')),
  )

export function useControls() {
  const [shown, setShown] = useState(true)
  const lastUsed = useRef(0)

  const mouse = useRef(true)
  useEffect(() => {
    const note = (event: PointerEvent) => {
      mouse.current = event.pointerType === 'mouse'
    }
    window.addEventListener('pointerdown', note, true)
    window.addEventListener('pointermove', note, true)
    return () => {
      window.removeEventListener('pointerdown', note, true)
      window.removeEventListener('pointermove', note, true)
    }
  }, [])

  const show = useCallback(() => {
    lastUsed.current = Date.now()
    setShown(true)
  }, [])

  useEffect(() => {
    if (!shown) return
    let timer: ReturnType<typeof setTimeout>
    const check = () => {
      const idle = Date.now() - lastUsed.current
      if (idle >= AFTER_MS && !inUse(mouse.current)) setShown(false)
      else timer = setTimeout(check, idle >= AFTER_MS ? AFTER_MS : AFTER_MS - idle)
    }
    lastUsed.current ||= Date.now()
    timer = setTimeout(check, AFTER_MS)
    return () => clearTimeout(timer)
  }, [shown])

  const toggle = () => (shown ? setShown(false) : show())
  return { shown, show, toggle }
}
