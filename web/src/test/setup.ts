import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

import { dropSavers } from '../reader/useProgress'

import { FakeEventSource } from './events'
import { installLayout } from './layout'

// jsdom has none of these. Native dialogs are only opened and closed here; the focus trap and
// Escape are the browser's own.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true
}
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  if (!this.open) return
  this.open = false
  this.dispatchEvent(new Event('close'))
}
HTMLElement.prototype.scrollIntoView ??= () => {}
HTMLElement.prototype.scrollTo ??= () => {}
HTMLElement.prototype.scrollBy ??= () => {}
// jsdom loads no pictures: each is ready as soon as it is asked for.
HTMLImageElement.prototype.decode ??= () => Promise.resolve()

beforeEach(() => {
  FakeEventSource.instances = []
  installLayout()
  sessionStorage.clear()
  localStorage.clear()
  vi.stubGlobal('EventSource', FakeEventSource)
})

afterEach(() => {
  cleanup()
  dropSavers()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  Object.defineProperty(document, 'hidden', { configurable: true, value: false })
})
