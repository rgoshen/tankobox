/** Where reading a comic starts again. */
import type { Schemas } from '../queries'

/** How far a place says a comic has been read, where the server has not said. */
export const statusOf = (page: number, finished: boolean): Schemas['Status'] =>
  finished ? 'read' : page ? 'in_progress' : 'unread'

/** The page to open at, counted from 0. A comic that was finished starts again, unless it is
 * being read again and has got part of the way. */
export function resumeAt(progress: Schemas['Progress'] | null, count: number): number {
  if (!progress) return 0
  const page = Math.max(0, Math.min(progress.page, count - 1))
  return progress.finished && page === count - 1 ? 0 : page
}
