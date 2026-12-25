/** Where reading a comic starts again. */
import type { Schemas } from '../queries'

/** How far a place says a comic has been read, where the server has not said. ``before`` is
 * whether it was finished once, so that any page of it counts. */
export const statusOf = (page: number, finished: boolean, before = false): Schemas['Status'] =>
  finished ? 'read' : page || before ? 'in_progress' : 'unread'

/** The page to open at, counted from 0. A comic that is read starts again. */
export function resumeAt(progress: Schemas['Progress'] | null, count: number): number {
  if (!progress || progress.finished) return 0
  return Math.max(0, Math.min(progress.page, count - 1))
}
