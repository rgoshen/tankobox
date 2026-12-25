/** Saving how far a comic has been read.
 *
 * Each comic has one saver, which outlives the reader: a place that could not be saved is tried
 * again, after ever longer waits, until it is, a newer one takes its place, or the page is left.
 * Only the newest is kept, so none is ever queued. Each request carries the saver's name and a
 * rising count, so that the server ignores one that arrives after a later one, and every one goes
 * on if the tab is closed. It also names the file the page is in, and the server stores nothing
 * once it knows of another, which is treated as a changed page is. It says how long ago its
 * place was reached, so that the server, which alone judges this, keeps what has been stored
 * since then by anyone else.
 *
 * A save names the reading it is of, one opening of the reader, so that the server can tell
 * reading a comic again from looking back in it. An end that was never saved, and that a newer
 * reading, a reading elsewhere or marking as unread takes the place of, is still owed to the
 * history: it is sent apart, as ``past``, until the server has it.
 */
import { type QueryClient, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'

import { api, ApiError } from '../api'
import { comicQuery, type Schemas } from '../queries'
import { errorText } from '../strings'
import { statusOf } from './resume'

type Comic = Schemas['ComicDetail']
type Of = Pick<Comic, 'id' | 'library_id'>

// Long enough that a run of turns is one save.
const AFTER_MS = 500
// The first wait after a failure, which doubles up to the longest.
const AGAIN_MS = 5000
const LONGEST_MS = 60_000
// A failed place this new is sent as it stands when the page is left, with no time to ask first.
const FRESH_MS = 60_000
// The most the server takes for an age, which a clock put right could make any size.
const OLDEST_MS = 1e12

export interface Place {
  page: number
  /** The last page has been seen. */
  finished: boolean
  /** The file it is a place in. */
  fingerprint: string
  /** The reading it is of. */
  reading: string
  /** That reading has seen the last page, at this place or before it. */
  ended: boolean
  /** Its pictures have come from that file. Until then the server is asked which file it has. */
  confirmed: boolean
  /** The reader has been told that the file is another one now, which the server may not
   * have read yet. */
  doubted: boolean
  made: number
  /** The count of the last report answered when it was reached. */
  heard: number
}

const again = (failures: number) => Math.min(AGAIN_MS * 2 ** (failures - 1), LONGEST_MS)

/** An end still owed to the history. */
interface Debt {
  place: Place
  failures: number
  timer?: ReturnType<typeof setTimeout>
}

// Not randomUUID, which a browser gives only to a page served over HTTPS.
export const randomName = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, '0'),
  ).join('')

export class Saver {
  private readonly name = randomName()
  private sequence = 0
  private answered = 0
  /** The newest place the server has not confirmed. */
  private unsaved: Place | undefined
  private left: Place | undefined
  /** The place whose save has gone, which may be later than leaving with it. */
  private sent: Place | undefined
  /** A change made instead of saving is on its way. */
  private held = false
  private sending: AbortController | undefined
  private timer: ReturnType<typeof setTimeout> | undefined
  /** The timer is for another try after a failure. */
  private retrying = false
  private failures = 0
  /** Why the last try failed, where it is something the person can put right. */
  private cause: string | undefined
  /** When the server last said the comic was read. */
  private stamp: string | null = null
  private readonly listeners = new Set<() => void>()
  private readonly debts = new Set<Debt>()
  /** The last reading that saw the last page. */
  private ended: string | undefined

  constructor(
    private readonly comic: Of,
    private readonly client: QueryClient,
  ) {}

  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => void this.listeners.delete(listener)
  }

  /** The place that could not be saved, while there is one. */
  readonly failed = (): Place | undefined => (this.failures ? this.unsaved : undefined)

  readonly why = (): string | undefined => (this.failures ? this.cause : undefined)

  /** A place the server has not confirmed, failed or not. */
  get pending(): Place | undefined {
    return this.unsaved
  }

  get heard(): string | null {
    return this.stamp
  }

  /** The server's record as the reader opens. */
  see(lastReadAt: string | null): void {
    if (!this.unsaved) this.stamp = lastReadAt
  }

  readonly save = (page: number, finished: boolean, fingerprint: string, reading: string): void => {
    const was = this.unsaved
    if (was?.finished && was.reading !== reading) this.owe(was)
    // What this reading finished stays so until the server has heard of it.
    const before = was?.reading === reading && was.fingerprint === fingerprint && was.finished
    if (finished || before) this.ended = reading
    this.unsaved = {
      page,
      finished: finished || before,
      fingerprint,
      reading,
      ended: this.ended === reading,
      confirmed: false,
      doubted: false,
      made: Date.now(),
      heard: this.answered,
    }
    this.held = false
    this.listen()
    // A turn does not wait for the pause before another try.
    if (this.retrying) this.still()
    this.failures = 0
    this.changed()
    this.wait(AFTER_MS)
  }

  /** The pictures of the newest place have come. */
  confirm(): void {
    if (!this.unsaved) return
    this.unsaved.confirmed = true
    this.unsaved.doubted = false
  }

  /** A picture has come from another file than the one the newest place is in. */
  doubt(): void {
    if (!this.unsaved) return
    this.unsaved.confirmed = false
    this.unsaved.doubted = true
  }

  /** Sends what is unsaved at once, as the reader is going. ``unloading`` where the whole page
   * may be, which leaves no time to ask the server anything first. */
  leave(unloading = false): void {
    // Whatever is waiting for its next try has no other chance.
    if (unloading) {
      for (const debt of this.debts) if (debt.timer !== undefined) void this.pay(debt)
    }
    const place = this.unsaved
    if (!place || this.held || place === this.sent) return
    // A place still being checked is sent as it stands if the page is going.
    if (place === this.left && !unloading) return
    // But nothing from a doubtful file: any page of it may be past the end of the file that
    // replaced it, and the server would take that for finishing it.
    if (unloading && place.doubted) return
    this.left = place
    const stale = this.failures > 0 && Date.now() - place.made > FRESH_MS
    void this.send(place, stale || (!unloading && !place.confirmed && !this.failures))
  }

  /** Stops saving while a mark, as read if ``finished``, is on its way. ``stead`` goes with the
   * mark: our name and count, where anything has been sent, so that the server ignores a save
   * of ours still on its way, and the reading whose unsaved end a mark as read stands for.
   * ``done`` lets go of what was waiting; ``failed`` goes on with it. */
  hold(finished: boolean) {
    this.sending?.abort()
    this.sending = undefined
    this.still()
    this.held = true
    const place = this.unsaved
    // A turn made since is newer than the change.
    const current = () => this.held && this.unsaved === place
    const number = this.sequence ? ++this.sequence : 0
    return {
      stead: {
        ...(number ? { reader: this.name, sequence: number } : {}),
        ...(finished && place?.finished ? { reading: place.reading } : {}),
      },
      done: () => {
        if (number) this.answered = number
        if (!current()) return
        if (!finished && place?.finished) this.owe(place)
        this.settle()
      },
      failed: () => {
        if (!current()) return
        this.held = false
        if (place) this.again()
      },
    }
  }

  /** Lets go of what is unsaved. */
  drop(): void {
    for (const debt of this.debts) clearTimeout(debt.timer)
    this.debts.clear()
    this.sending?.abort()
    this.sending = undefined
    this.settle()
  }

  /** Tries again after a wait that doubles with each failure. */
  private again(): void {
    this.failures++
    this.left = this.sent = undefined
    this.changed()
    if (this.timer !== undefined) return
    this.retrying = true
    this.wait(again(this.failures))
  }

  private owe(place: Place): void {
    // A page from a doubtful file may only look like its end.
    if (place.doubted) return
    const debt = { place, failures: 0 }
    this.debts.add(debt)
    this.listen()
    void this.pay(debt)
  }

  /** Sends an end for the history, which moves no place and so has none in the count. */
  private async pay(debt: Debt): Promise<void> {
    clearTimeout(debt.timer)
    debt.timer = undefined
    const { page, fingerprint, reading } = debt.place
    try {
      // Under our name, so that a record this makes is known for ours.
      await api(`/api/comics/${this.comic.id}/progress`, {
        method: 'PUT',
        json: { page, finished: true, v: fingerprint, reading, past: true, reader: this.name },
        keepalive: true,
      })
    } catch (error) {
      if (!this.debts.has(debt)) return
      // Gone, signed out, or another file now, whose history this end is not.
      const final =
        error instanceof ApiError &&
        (error.status === 404 || error.status === 401 || error.code === 'file_changed')
      if (!final) {
        debt.timer = setTimeout(() => void this.pay(debt), again(++debt.failures))
        return
      }
    }
    this.debts.delete(debt)
    if (!this.unsaved) this.unlisten()
    this.stale()
  }

  /** The comic and its library's lists are out of date. */
  private stale(): void {
    void this.client.invalidateQueries({ queryKey: comicQuery(this.comic.id).queryKey })
    void this.client.invalidateQueries({ queryKey: ['browse', this.comic.library_id] })
  }

  private settle(): void {
    this.still()
    this.unsaved = this.left = this.sent = undefined
    this.held = false
    this.failures = 0
    if (!this.debts.size) this.unlisten()
    this.changed()
  }

  private unlisten(): void {
    window.removeEventListener('pagehide', this.onHide)
    document.removeEventListener('visibilitychange', this.onVisibility)
  }

  private listen(): void {
    window.addEventListener('pagehide', this.onHide)
    document.addEventListener('visibilitychange', this.onVisibility)
  }

  private readonly onHide = () => this.leave(true)

  private readonly onVisibility = () => {
    if (document.hidden) this.leave(true)
  }

  private still(): void {
    clearTimeout(this.timer)
    this.timer = undefined
    this.retrying = false
  }

  private wait(ms: number): void {
    this.timer ??= setTimeout(() => {
      this.timer = undefined
      this.retrying = false
      if (!this.unsaved) return
      this.sending?.abort()
      // The end of a comic, anything late, and a place whose pictures have not come are
      // checked against what the server has now.
      const { finished, confirmed } = this.unsaved
      void this.send(this.unsaved, this.failures > 0 || finished || !confirmed)
    }, ms)
  }

  /** What may still be sent of ``place``, judged by the comic as the server has it now. */
  private async check(place: Place, signal: AbortSignal): Promise<Place | undefined> {
    const now = await api<Comic>(`/api/comics/${this.comic.id}`, { signal })
    const replaced = now.fingerprint !== place.fingerprint
    if (!replaced) {
      // The server may not have read the new file yet. An end waits for it a while, after
      // which the file is evidently the one it was.
      if (place.doubted && place.finished && Date.now() - place.made < FRESH_MS) {
        throw new Error('not yet read')
      }
      return place
    }
    // What is on show is brought up to date with the file.
    this.client.setQueryData(comicQuery(this.comic.id).queryKey, now)
    // Another file: its end is not the old one's, so nothing may finish it.
    if (place.page >= (now.page_count ?? 0) - 1) return undefined
    return { ...place, finished: false, fingerprint: now.fingerprint ?? place.fingerprint }
  }

  private async send(place: Place, check: boolean): Promise<void> {
    const key = comicQuery(this.comic.id).queryKey
    const show = (progress: Comic['progress']) =>
      this.client.setQueryData(key, (old) => old && { ...old, progress })
    const sending = (this.sending = new AbortController())
    try {
      const allowed = check ? await this.check(place, sending.signal) : place
      if (sending !== this.sending) return
      if (!allowed) return this.settle()
      // Shown at once, for the page the person goes back to.
      const was = this.client.getQueryData(key)?.progress
      // What was read stays so within the reading that finished it.
      const finished = allowed.finished || (!!was?.finished && allowed.ended)
      show({
        page: allowed.page,
        finished,
        status: statusOf(allowed.page, finished, !!was?.finished),
        last_read_at: was?.last_read_at ?? '',
        status_changed_at: was?.status_changed_at ?? null,
      })
      this.sent = place
      const number = ++this.sequence
      const stored = await api<Schemas['Progress']>(`/api/comics/${this.comic.id}/progress`, {
        method: 'PUT',
        json: {
          page: allowed.page,
          finished: allowed.finished || undefined,
          v: allowed.fingerprint,
          reading: allowed.reading,
          reader: this.name,
          sequence: number,
          // Read afresh each time the request is written out, as it is again after a 503.
          get age() {
            return Math.min(Math.max(0, Date.now() - allowed.made), OLDEST_MS)
          },
          heard: allowed.heard,
        },
        keepalive: true,
        signal: sending.signal,
      })
      if (sending !== this.sending) return
      this.answered = number
      this.stamp = stored.last_read_at
      if (this.unsaved === place) this.settle()
      // An answer from before this may still be on its way.
      await this.client.cancelQueries({ queryKey: key })
      show(stored)
      // An end adds to the history, which only asking for the comic tells.
      if (allowed.finished) this.stale()
      else void this.client.invalidateQueries({ queryKey: ['browse', this.comic.library_id] })
    } catch (error) {
      if (sending.signal.aborted || sending !== this.sending) return
      // A comic that is gone has no place to keep, and nor has someone signed out.
      if (error instanceof ApiError && (error.status === 404 || error.status === 401)) {
        return this.settle()
      }
      // The file is another one now, which asking for the comic shows the reader.
      if (!check && error instanceof ApiError && error.code === 'file_changed') {
        return this.send(place, true)
      }
      const full = error instanceof ApiError && error.code === 'disk_full'
      this.cause = full ? errorText(error) : undefined
      this.again()
    }
  }

  private changed(): void {
    for (const listener of this.listeners) listener()
  }
}

const savers = new Map<number, Saver>()

export function saverFor(comic: Of, client: QueryClient): Saver {
  let saver = savers.get(comic.id)
  if (!saver) savers.set(comic.id, (saver = new Saver(comic, client)))
  return saver
}

/** On signing out: nothing more is saved. */
export function dropSavers(): void {
  for (const saver of savers.values()) saver.drop()
  savers.clear()
}

export function useProgress(comic: Of) {
  const client = useQueryClient()
  const [saver] = useState(() => saverFor(comic, client))
  const failed = useSyncExternalStore(saver.subscribe, saver.failed)
  const why = useSyncExternalStore(saver.subscribe, saver.why)
  useEffect(() => () => saver.leave(), [saver])
  return { saver, failed: !!failed, why }
}

/** For a page that is not the reader: the place still waiting to be saved, if saving failed. */
export function useUnsaved(comic: Of): Place | undefined {
  const client = useQueryClient()
  const saver = saverFor(comic, client)
  return useSyncExternalStore(saver.subscribe, saver.failed)
}
