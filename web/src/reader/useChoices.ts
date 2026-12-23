/** How the person likes to read: remembered in this browser.
 *
 * How pages are shown goes by the type of library, as manga and comics are read differently. A
 * switched direction goes with the one comic: it is that comic's details which were wrong or
 * missing, and others of its library may be right.
 */
import { useState } from 'react'

import { libraryTypeValues, type components } from '../api-types'
import type { Direction, Fit, Mode } from './spreads'
import { latest, read, write } from './storage'

type LibraryType = components['schemas']['LibraryType']

export const ZOOMS = [50, 75, 100, 125, 150, 200, 250, 300, 400]

export interface Choices {
  mode: Mode
  fit: Fit
  zoom: number
}

const STORE = () => localStorage
// The whole page in the window.
const FIRST: Choices = { mode: 'single', fit: 'zoom', zoom: 100 }

const directions = latest(
  STORE,
  'tankobox.directions',
  200,
  (value): value is Direction => value === 'ltr' || value === 'rtl',
)

function stored(type: LibraryType): Choices {
  const { mode, fit, zoom } = (read(STORE, `tankobox.reader.${type}`) ?? {}) as Partial<Choices>
  return {
    mode: mode === 'double' ? 'double' : FIRST.mode,
    fit: fit === 'width' || fit === 'height' ? fit : FIRST.fit,
    zoom: ZOOMS.includes(zoom!) ? zoom! : FIRST.zoom,
  }
}

export function useChoices(type: LibraryType = libraryTypeValues[0]!) {
  const [choices, setChoices] = useState(() => stored(type))
  const choose = (changes: Partial<Choices>) => {
    const next = { ...choices, ...changes }
    setChoices(next)
    write(STORE, `tankobox.reader.${type}`, next)
  }
  return [choices, choose] as const
}

/** The comic's own direction, unless it has been switched for this comic. */
export function useDirection(comic: { id: number; reading_direction: Direction }) {
  const key = String(comic.id)
  const [direction, setDirection] = useState(() => directions.get(key) ?? comic.reading_direction)
  const choose = (next: Direction) => {
    setDirection(next)
    directions.set(key, next === comic.reading_direction ? undefined : next)
  }
  return [direction, choose] as const
}
