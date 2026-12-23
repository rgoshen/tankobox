/** Where each list was left, by history entry, so that going back and reloading return there.
 *
 * They are kept in the tab's session storage, which outlives a reload as the history does. A
 * browser that stores nothing still has them while the page is open.
 */
export interface Place {
  /** The first item of the first row on screen. */
  anchor: number
  /** How far that row is scrolled past; below zero above the grid. */
  delta: number
  /** The item with the tab stop. */
  active: number
}

const STORE = 'tankobox.places'
const KEPT = 50

// The oldest first. Read once, as only this page writes them while it is open.
let places: Map<string, Place> | undefined

function load(): Map<string, Place> {
  if (places) return places
  try {
    places = new Map(JSON.parse(sessionStorage.getItem(STORE) ?? '[]') as [string, Place][])
  } catch {
    places = new Map()
  }
  return places
}

export const recall = (key: string): Place | undefined => load().get(key)

export function keep(key: string, place: Place): void {
  const all = load()
  // Set again from the end, so that the one in use is the last to be dropped.
  all.delete(key)
  all.set(key, { ...place })
  for (const oldest of all.keys()) {
    if (all.size <= KEPT) break
    all.delete(oldest)
  }
  try {
    sessionStorage.setItem(STORE, JSON.stringify([...all]))
  } catch {
    // Full or refused: they are lost on a reload, and nothing else.
  }
}
