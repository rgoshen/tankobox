/** Which pages are seen together, and how large they are drawn. */

export interface Size {
  width: number
  height: number
}

export type Mode = 'single' | 'double'
export type Direction = 'ltr' | 'rtl'
export type Fit = 'width' | 'height' | 'zoom'

/** What a page is taken for while its size is not known. */
export const TALL: Size = { width: 800, height: 1200 }

const isWide = (page: Size) => page.width > page.height

/** The pages seen together, in reading order. Each holds its page indexes in the order they
 * stand on screen, from the left. In double mode the cover and any wide page are alone. */
export function buildSpreads(pages: Size[], mode: Mode, direction: Direction): number[][] {
  const spreads: number[][] = []
  for (let at = 0; at < pages.length; at++) {
    const next = pages[at + 1]
    if (mode === 'double' && at > 0 && next && !isWide(pages[at]!) && !isWide(next)) {
      spreads.push(direction === 'rtl' ? [at + 1, at] : [at, at + 1])
      at++
    } else {
      spreads.push([at])
    }
  }
  return spreads
}

/** Which spread a page is in. One past the end is in the last. */
export function spreadAt(spreads: number[][], page: number): number {
  const at = spreads.findIndex((spread) => spread.includes(page))
  return at < 0 ? spreads.length - 1 : at
}

/** A size for every page, from a list that may leave some out. */
export function everyPage(count: number, sizes: (Size & { index: number })[]): Size[] {
  const pages = Array.from({ length: count }, () => TALL)
  for (const { index, width, height } of sizes) {
    if (index < count && width > 0 && height > 0) pages[index] = { width, height }
  }
  return pages
}

/** The size each page of a spread is drawn at: side by side, all of one height. Zoom is a
 * percentage of the size at which all of them fit on the stage. */
export function fitPages(pages: Size[], fit: Fit, zoom: number, stage: Size): Size[] {
  // The width of the whole spread for each unit of height.
  const across = pages.reduce((sum, page) => sum + page.width / page.height, 0)
  const toWidth = stage.width / across
  const height =
    fit === 'width'
      ? toWidth
      : fit === 'height'
        ? stage.height
        : (Math.min(stage.height, toWidth) * zoom) / 100
  return pages.map((page) => ({
    width: Math.round((height * page.width) / page.height),
    height: Math.round(height),
  }))
}
