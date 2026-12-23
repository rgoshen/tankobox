import { expect, test } from 'vitest'

import { buildSpreads, everyPage, fitPages, spreadAt, TALL } from './spreads'

const tall = { width: 800, height: 1200 }
const wide = { width: 1600, height: 1200 }

test('cover is alone, then pairs', () =>
  expect(buildSpreads([tall, tall, tall, tall], 'double', 'ltr')).toEqual([[0], [1, 2], [3]]))

test('wide page is alone', () =>
  expect(buildSpreads([tall, tall, wide, tall, tall], 'double', 'ltr')).toEqual([
    [0],
    [1],
    [2],
    [3, 4],
  ]))

test('right to left swaps the pair on screen', () =>
  expect(buildSpreads([tall, tall, tall], 'double', 'rtl')).toEqual([[0], [2, 1]]))

test('single mode is a page at a time, and no pages are no spreads', () => {
  expect(buildSpreads([tall, wide, tall], 'single', 'rtl')).toEqual([[0], [1], [2]])
  expect(buildSpreads([], 'double', 'ltr')).toEqual([])
})

/** A repeatable stream of numbers, so that a failure can be run again. */
function random(seed: number) {
  let state = seed
  return () => (state = (state * 48271) % 2147483647) / 2147483647
}

test('any list of pages keeps every page once, in order, with cover and wide pages alone', () => {
  for (let seed = 1; seed <= 500; seed++) {
    const next = random(seed)
    const pages = Array.from({ length: 1 + Math.floor(next() * 30) }, () => {
      const at = next()
      return at < 0.25 ? wide : at < 0.3 ? { width: 900, height: 900 } : tall
    })
    for (const direction of ['ltr', 'rtl'] as const) {
      const spreads = buildSpreads(pages, 'double', direction)
      const reading = spreads.map((s) => [...s].sort((a, b) => a - b))
      expect(reading.flat()).toEqual(pages.map((_, i) => i))
      for (const [n, spread] of spreads.entries()) {
        expect(spread).toEqual(direction === 'rtl' ? [...reading[n]!].reverse() : reading[n])
        expect(spread.length).toBeLessThanOrEqual(2)
        if (spread.length === 2) {
          expect(spread).not.toContain(0)
          for (const i of spread) expect(pages[i]!.width).toBeLessThanOrEqual(pages[i]!.height)
        }
      }
      // Two tall pages are only apart where the one before was taken with its neighbour.
      for (let n = 1; n < spreads.length - 1; n++) {
        if (spreads[n]!.length !== 1 || spreads[n + 1]!.length !== 1) continue
        const pair = [reading[n]![0]!, reading[n + 1]![0]!]
        expect(pair.some((i) => pages[i]!.width > pages[i]!.height)).toBe(true)
      }
    }
  }
})

test('the spread holding a page is found, and a page past the end is the last', () => {
  const spreads = buildSpreads([tall, tall, tall, tall], 'double', 'rtl')
  expect([0, 1, 2, 3, 99].map((page) => spreadAt(spreads, page))).toEqual([0, 1, 1, 2, 2])
})

test('pages the server did not measure are taken as tall', () => {
  expect(everyPage(3, [{ index: 1, ...wide }])).toEqual([TALL, wide, TALL])
  expect(everyPage(2, [{ index: 5, ...wide }])).toEqual([TALL, TALL])
  expect(everyPage(2, [{ index: 0, width: 0, height: 0 }])).toEqual([TALL, TALL])
})

const stage = { width: 1000, height: 600 }
const box = (width: number, height: number) => ({ width, height })

test('fit width fills the width, fit height the height', () => {
  expect(fitPages([tall], 'width', 100, stage)).toEqual([box(1000, 1500)])
  expect(fitPages([tall], 'height', 100, stage)).toEqual([box(400, 600)])
  expect(fitPages([wide], 'height', 100, stage)).toEqual([box(800, 600)])
})

test('a pair shares one height', () => {
  expect(fitPages([tall, tall], 'width', 100, stage)).toEqual([box(500, 750), box(500, 750)])
  expect(fitPages([tall, tall], 'height', 100, stage)).toEqual([box(400, 600), box(400, 600)])
})

test('zoom is a share of the size that shows the whole page', () => {
  expect(fitPages([tall], 'zoom', 100, stage)).toEqual([box(400, 600)])
  expect(fitPages([tall], 'zoom', 250, stage)).toEqual([box(1000, 1500)])
  expect(fitPages([wide], 'zoom', 50, { width: 400, height: 900 })).toEqual([box(200, 150)])
})
