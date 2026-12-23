/** Page pictures, fetched and decoded before they are needed.
 *
 * Each is fetched here rather than by an <img>, so that the reader can cancel one that a jump
 * has made useless, have no more than a few on the way, and know why one failed. Only what is
 * wanted is held: a decoded page is large.
 */
import { useEffect, useState, useSyncExternalStore } from 'react'

import { ApiError, request } from '../api'
import { widthValues } from '../api-types'

export const AT_ONCE = 6

/** The smallest width the server offers that covers ``css`` pixels on this screen, or else
 * its largest. */
export function pickWidth(css: number, density: number): number {
  const needed = css * density
  return widthValues.find((width) => width >= needed) ?? Math.max(...widthValues)
}

const changed = () => new ApiError(409, '', 'file_changed')

/** The server answers a fingerprint that is no longer the comic's with the file that is there
 * now, and says which only in the ETag: ``"<fingerprint>-…"``. A placeholder has none. */
export function sameFile(response: Response, url: string): Response {
  const asked = new URLSearchParams(url.split('?')[1]).get('v')
  const etag = response.headers.get('ETag')?.replace(/^W\//, '')
  if (asked && etag && !etag.startsWith(`"${asked}-`)) throw changed()
  return response
}

export type Page =
  | { state: 'loading' }
  /** ``broken`` marks the placeholder the server sends for a page it can't show. */
  | { state: 'ready'; image: HTMLImageElement; broken: boolean }
  | { state: 'failed'; error: ApiError }

interface Entry {
  page: Page
  /** Set while it is on the way. */
  cancel?: AbortController
  /** The blob URL that holds its bytes. */
  held?: string
}

export class PageLoader {
  private entries = new Map<string, Entry>()
  private order: string[] = []
  private listeners = new Set<() => void>()
  private version = 0

  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => void this.listeners.delete(listener)
  }

  readonly changes = () => this.version

  get(url: string): Page | undefined {
    return this.entries.get(url)?.page
  }

  /** Fetches ``urls``, the first of them first, and lets go of all but those and ``keep``. */
  want(urls: string[], keep: string[] = []): void {
    this.order = urls
    const held = new Set([...urls, ...keep])
    for (const [url, entry] of this.entries) if (!held.has(url)) this.drop(url, entry)
    for (const url of urls) {
      if (!this.entries.has(url)) this.entries.set(url, { page: { state: 'loading' } })
    }
    this.pump()
    this.changed()
  }

  /** Asks again for one that failed. */
  retry(url: string): void {
    const failed = this.entries.get(url)
    if (failed?.page.state !== 'failed') return
    if (failed.held) URL.revokeObjectURL(failed.held)
    this.entries.set(url, { page: { state: 'loading' } })
    this.pump()
    this.changed()
  }

  /** Asks again for every one that failed. */
  retryFailed(): void {
    for (const url of this.entries.keys()) this.retry(url)
  }

  dispose(): void {
    this.order = []
    for (const [url, entry] of this.entries) this.drop(url, entry)
  }

  private drop(url: string, entry: Entry): void {
    this.entries.delete(url)
    entry.cancel?.abort()
    if (entry.held) URL.revokeObjectURL(entry.held)
  }

  private changed(): void {
    this.version++
    for (const listener of this.listeners) listener()
  }

  private pump(): void {
    let free = AT_ONCE
    for (const entry of this.entries.values()) if (entry.cancel) free--
    for (const url of this.order) {
      if (free <= 0) return
      const entry = this.entries.get(url)
      if (!entry || entry.cancel || entry.page.state !== 'loading') continue
      free--
      void this.load(url, entry)
    }
  }

  private async load(url: string, entry: Entry): Promise<void> {
    const cancel = (entry.cancel = new AbortController())
    let page: Page
    try {
      const response = sameFile(await request(url, { signal: cancel.signal }), url)
      const blob = await response.blob()
      cancel.signal.throwIfAborted()
      entry.held = URL.createObjectURL(blob)
      const image = await decoded(entry.held)
      page = { state: 'ready', image, broken: response.headers.get('X-Page-Error') === '1' }
    } catch (error) {
      const known = error instanceof ApiError ? error : new ApiError(0, '', 'undecodable')
      // Only a comic whose file has been replaced is asked for a page it does not have.
      page = { state: 'failed', error: known.code === 'page_not_found' ? changed() : known }
    }
    // Dropped while on the way: its blob URL is gone already, or was never made.
    if (cancel.signal.aborted) return
    entry.page = page
    entry.cancel = undefined
    this.pump()
    this.changed()
  }
}

/** The picture, once it can be drawn without a blank moment. */
async function decoded(src: string): Promise<HTMLImageElement> {
  const image = new Image()
  image.draggable = false
  image.src = src
  try {
    await image.decode()
  } catch (error) {
    // Safari turns down some very large pictures that it can draw all the same.
    if (!(image.complete && image.naturalWidth)) throw error
  }
  return image
}

/** A page of the comic as it is asked for. */
export interface Wanted {
  index: number
  url: string
}

const key = (pages: Wanted[]) => JSON.stringify(pages.map((page) => page.url))

/** A loader that lives as long as the reader does. */
export function useLoader(): PageLoader {
  const [loader] = useState(() => new PageLoader())
  useSyncExternalStore(loader.subscribe, loader.changes)
  useEffect(() => () => loader.dispose(), [loader])
  return loader
}

/** The narrowest of the server's widths that covers ``css`` pixels and whose picture is held
 * already, or else the one to ask for. So a smaller size, or a little resizing, asks for
 * nothing. */
export function heldWidth(
  loader: PageLoader,
  url: (width: number) => string,
  css: number,
): number {
  const needed = pickWidth(css, window.devicePixelRatio)
  const held = widthValues.find((w) => w >= needed && loader.get(url(w))?.state === 'ready')
  return held ?? needed
}

/** Fetches the pages on screen, then ``ahead``. What is on screen stays until every page of
 * ``current`` has arrived or failed, so that there is no blank moment between them. */
export function usePreload(loader: PageLoader, current: Wanted[], ahead: string[]) {
  const ready = current.every(({ url }) => (loader.get(url)?.state ?? 'loading') !== 'loading')
  const [last, setLast] = useState<Wanted[]>([])
  if (ready && key(last) !== key(current)) setLast(current)
  const shown = ready ? current : last

  const wanted = JSON.stringify([
    [...current.map((page) => page.url), ...ahead],
    shown.map((page) => page.url),
  ])
  useEffect(() => {
    const [urls, keep] = JSON.parse(wanted) as [string[], string[]]
    loader.want(urls, keep)
  }, [loader, wanted])

  return { shown, ready }
}
