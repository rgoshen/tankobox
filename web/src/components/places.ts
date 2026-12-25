/** Where each list was left, by history entry, so that going back and reloading return there.
 *
 * They are kept in the tab's session storage, which outlives a reload as the history does. A
 * browser that stores nothing still has them while the page is open.
 */
/** The `delta` of a list whose page is not scrolled at all, whatever is above the grid by the
 * time it is drawn again. */
export const TOP = -Number.MAX_SAFE_INTEGER

export interface Place {
  /** The first item of the first row on screen. */
  anchor: number
  /** How far that row is scrolled past; below zero above the grid, and `TOP` at the very top. */
  delta: number
  /** The item with the tab stop. */
  active: number
}

const STORE = 'tankobox.places'
const KEPT = 50

const isIndex = (value: unknown) => Number.isSafeInteger(value) && (value as number) >= 0

// A number gone wrong would put the list nowhere, and draw nothing, or leave it no tab stop.
function isEntry(entry: unknown): entry is [string, Place] {
  if (!Array.isArray(entry) || typeof entry[0] !== 'string') return false
  const place = entry[1] as Partial<Place> | null
  return isIndex(place?.anchor) && isIndex(place?.active) && Number.isFinite(place?.delta)
}

// The oldest first. Read once, as only this page writes them while it is open.
let places: Map<string, Place> | undefined

function load(): Map<string, Place> {
  if (places) return places
  try {
    const stored = JSON.parse(sessionStorage.getItem(STORE) ?? '[]') as unknown[]
    places = new Map(stored.filter(isEntry))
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
