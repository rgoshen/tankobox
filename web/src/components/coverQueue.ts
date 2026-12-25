/** Which covers may load now.
 *
 * A browser allows only six connections to a plain-HTTP server, and one is the live update
 * stream. So a few covers load at once, those on screen first, and one that is scrolled past
 * before its turn is never asked for.
 */
const AT_ONCE = 4

interface Ticket {
  onScreen: () => boolean
  start: () => void
}

const waiting: Ticket[] = []
let loading = 0

function next(): void {
  while (loading < AT_ONCE && waiting.length) {
    const at = waiting.findIndex((ticket) => ticket.onScreen())
    const [ticket] = waiting.splice(Math.max(at, 0), 1)
    loading++
    ticket!.start()
  }
}

/** Calls `start` when there is room. The result must be called once the load has ended, or is
 * no longer wanted; calling it again does nothing. */
export function queueCover(onScreen: () => boolean, start: () => void): () => void {
  const ticket = { onScreen, start }
  let done = false
  waiting.push(ticket)
  next()
  return () => {
    if (done) return
    done = true
    const at = waiting.indexOf(ticket)
    if (at >= 0) waiting.splice(at, 1)
    else loading--
    next()
  }
}
