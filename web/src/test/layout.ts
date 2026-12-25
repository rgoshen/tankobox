/** jsdom lays nothing out. This gives the virtual grids, and the page round them, a width,
 * and the window a scroll. */
import { act } from '@testing-library/react'

let width = 1000
let scrolled = 0
let gridTop = 0
const observers = new Set<() => void>()

class FakeResizeObserver {
  private readonly callback: () => void
  constructor(callback: () => void) {
    this.callback = callback
  }
  observe(): void {
    observers.add(this.callback)
  }
  unobserve(): void {}
  disconnect(): void {
    observers.delete(this.callback)
  }
}

export function installLayout(): void {
  width = 1000
  scrolled = 0
  gridTop = 0
  observers.clear()
  window.ResizeObserver = FakeResizeObserver as unknown as typeof ResizeObserver
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
    configurable: true,
    get(this: HTMLElement) {
      return this.matches('.virtual, .browse') ? width : 0
    },
  })
  // The grid starts where it is put, the top unless said, and moves up as the page scrolls.
  HTMLElement.prototype.getBoundingClientRect = function (this: HTMLElement) {
    return new DOMRect(0, this.classList.contains('virtual') ? gridTop - scrolled : 0, width, 0)
  }
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => scrolled })
  window.scrollTo = ((x: number | ScrollToOptions, y?: number) => {
    const to = Math.max(0, typeof x === 'number' ? (y ?? 0) : (x.top ?? 0))
    if (to === scrolled) return
    scrolled = to
    // As in a browser, the event comes after the call has returned.
    queueMicrotask(() => window.dispatchEvent(new Event('scroll')))
  }) as typeof window.scrollTo
}

/** Puts every grid this far down the page. Call it before drawing one. */
export function setGridTop(top: number): void {
  gridTop = top
}

/** Changes the width of every grid and of the page round it, as turning a phone does. */
export function setGridWidth(next: number): void {
  width = next
  act(() => observers.forEach((notify) => notify()))
}

/** Scrolls the window, as the person does. */
export async function scrollWindow(y: number): Promise<void> {
  await act(async () => {
    window.scrollTo(0, y)
    await Promise.resolve()
  })
}
