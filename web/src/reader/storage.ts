/** What the reader keeps in the browser. A browser that stores nothing, or has something else
 * stored under these names, is no worse off than a first visit. */

export function read(store: () => Storage, name: string): unknown {
  try {
    return JSON.parse(store().getItem(name) ?? 'null') as unknown
  } catch {
    return null
  }
}

export function write(store: () => Storage, name: string, value: unknown): void {
  try {
    store().setItem(name, JSON.stringify(value))
  } catch {
    // Full or refused: it is forgotten on a reload, and nothing else.
  }
}

/** A list of the latest ``kept`` values by key, the oldest dropped first. ``is`` turns down
 * whatever is not one. */
export function latest<T>(
  store: () => Storage,
  name: string,
  kept: number,
  is: (value: unknown) => value is T,
) {
  const entries = (): [string, T][] => {
    const stored = read(store, name)
    if (!Array.isArray(stored)) return []
    return stored.filter((entry): entry is [string, T] => Array.isArray(entry) && is(entry[1]))
  }
  return {
    get: (key: string): T | undefined => entries().find(([at]) => at === key)?.[1],
    /** Leave ``value`` out to forget the key. */
    set: (key: string, value: T | undefined): void => {
      const rest = entries().filter(([at]) => at !== key)
      if (value !== undefined) rest.push([key, value])
      write(store, name, rest.slice(-kept))
    },
  }
}

export interface OpenPage {
  page: number
  /** The page that was sent to be saved for it. */
  saved: number
  /** When the server had last said the comic was read. */
  seen: string | null
  /** The name of the reading, while the reader is open on this entry. */
  reading?: string
  /** That reading has seen the last page. */
  ended?: boolean
}

/** The page each entry of the history was on, so that a reload stays there while nothing newer
 * is known. */
export const openPages = latest(
  () => sessionStorage,
  'tankobox.reading',
  20,
  (value): value is OpenPage =>
    typeof value === 'object' &&
    value !== null &&
    Number.isInteger((value as OpenPage).page) &&
    Number.isInteger((value as OpenPage).saved),
)
