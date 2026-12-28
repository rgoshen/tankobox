/** The covers view: where a long name is cut, which only a browser that lays the page out can
 * show. How many columns there are is not asserted: scroll bars and fonts differ. */
import { rmSync } from 'node:fs'
import path from 'node:path'

import { addLibrary, expect, type Page, setUp, test } from '../../web/e2e/fixtures.ts'
import { addRule, cut, SPACED, under } from '../../web/e2e/measure.ts'

const HEADERS = { 'X-Tankobox': '1' }
const LONG = 'A very long invented name '.repeat(5).trim()
const WIDTHS = [1280, 1024, 390, 360]

/** How many numbers reach out of their cell. */
const outside = (page: Page) =>
  page.locator('.name-keep').evaluateAll(
    (parts) =>
      parts.filter((part) => {
        const box = part.getBoundingClientRect()
        const cell = part.closest('[role="gridcell"]')!.getBoundingClientRect()
        return box.left < cell.left - 1 || box.right > cell.right + 1
      }).length,
  )

/** The cells whose last line runs past the foot of their row, which is the top of the next
 * row's cover, or the end of the grid. */
const spilling = (page: Page) =>
  page.getByRole('gridcell').evaluateAll((cells) =>
    cells
      .filter((cell) => {
        const lines = cell.querySelectorAll('.cell-title, .cell-detail, .cell-status')
        const last = Math.max(...[...lines].map((line) => line.getBoundingClientRect().bottom))
        return last > cell.closest('[role="row"]')!.getBoundingClientRect().bottom + 0.5
      })
      .map((cell) => cell.textContent),
  )

/** How many lines each of these takes in a cell, counted in the line of its numbers, which is
 * never more than one, so that no font's own height is assumed. */
const lines = (page: Page, cell: string, part: string) =>
  page.locator(cell).evaluate((element, selector) => {
    const height = (of: string) => element.querySelector(of)!.getBoundingClientRect().height
    return Math.round(height(selector) / height('.name-keep'))
  }, part)

test('under a cover a long name keeps its volume and number', async ({ page, server }) => {
  await server.start('titled')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  const answer = await page.request.get(`${server.url}/api/comics?limit=20`)
  const { items } = (await answer.json()) as { items: { id: number; file_name: string }[] }
  const idOf = (n: number) =>
    items.find((item) => item.file_name === `Invented Comic 00${n}.cbz`)!.id
  for (const n of [2, 6]) {
    await page.request.put(`${server.url}/api/comics/${idOf(n)}/progress`, {
      data: { page: 1 },
      headers: HEADERS,
    })
  }
  const links = page.getByRole('grid', { name: 'Comics' }).getByRole('link')

  for (const width of WIDTHS) {
    const at = `${width} px`
    // Tall enough that every row is drawn.
    await page.setViewportSize({ width, height: 1400 })
    await page.goto(`${server.url}/libraries/${library}`)
    await expect(links).toHaveCount(6)
    await expect(
      page.getByRole('link', { name: `${LONG} Vol. 2 #7 Page 2 of 4`, exact: true }),
    ).toBeVisible()
    await expect(page.locator('.cell-status')).toHaveText(['Page 2 of 4', 'Page 2 of 4'])
    // Every number is wholly in its cell, and the long names are what is cut.
    expect(await outside(page), at).toBe(0)
    expect(await cut(page, '.name-keep'), at).toEqual([])
    expect((await cut(page, '.name-cut')).length, at).toBeGreaterThan(0)
    expect(await spilling(page), at).toEqual([])
    // In a title the name has two lines to be read in, over the numbers.
    const titled = `a[href="/comics/${idOf(6)}"]`
    expect(await lines(page, titled, '.cell-title .name-cut'), at).toBe(2)

    for (const [n, part, name] of [
      [6, '.cell-title', `${LONG} Vol. 2 #7`],
      [2, '.cell-detail', `${LONG} Vol. 2 #1234`],
    ] as const) {
      const found = await under(page, `a[href="/comics/${idOf(n)}"] ${part}`)
      expect(found, `${part} at ${at}`).toEqual({ link: `/comics/${idOf(n)}`, hover: name })
    }
  }

  // A file that is gone. Spaced as a reader may have it, the problem takes two lines in any
  // font, and the name over it has one.
  rmSync(path.join(server.library, 'Invented Comic 006.cbz'))
  await page.request.post(`${server.url}/api/libraries/${library}/scan`, { headers: HEADERS })
  await expect
    .poll(async () => {
      const now = await page.request.get(`${server.url}/api/comics?status=missing`)
      return ((await now.json()) as { total: number }).total
    })
    .toBe(1)
  await page.setViewportSize({ width: 360, height: 1400 })
  await page.reload()
  await expect(links).toHaveCount(6)
  await addRule(page, SPACED)
  const gone = `a[href="/comics/${idOf(6)}"]`
  await expect(page.locator(`${gone} .cell-status`)).toHaveText('Missing: its file is gone')
  await expect(page.locator(`${gone} .name-keep`)).toHaveText('Vol. 2 #7')
  expect(await cut(page, `${gone} .cell-status`)).toEqual([])
  expect(await cut(page, `${gone} .name-keep`)).toEqual([])
  expect(await outside(page)).toBe(0)
  expect(await lines(page, gone, '.cell-status')).toBe(2)
  expect.soft(await lines(page, gone, '.cell-title .name-cut')).toBe(1)
  expect(await spilling(page)).toEqual([])
})

/** Each name with its numbers: how much of the name shows, of how much, and whether the numbers
 * are cut, which they may be only once the name has given them all the room it can. */
const named = (page: Page) =>
  page.locator('.name').evaluateAll((names) =>
    names.map((name) => {
      const [first, keep] = name.children as unknown as [HTMLElement, HTMLElement]
      const em = parseFloat(getComputedStyle(first).fontSize)
      const range = document.createRange()
      range.selectNodeContents(first)
      return {
        text: name.textContent,
        inTitle: !!name.closest('.cell-title'),
        ownLine: keep.getBoundingClientRect().top >= first.getBoundingClientRect().bottom - 1,
        shows: first.getBoundingClientRect().width,
        of: range.getBoundingClientRect().width,
        least: 3 * em,
        cut: keep.scrollWidth > keep.clientWidth + 1,
        ellipsis: getComputedStyle(keep).textOverflow,
      }
    }),
  )

test('under a cover a very long number leaves the start of the name', async ({ page, server }) => {
  await server.start('numbers')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')

  let cuts = 0
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 1400 })
    await page.goto(`${server.url}/libraries/${library}`)
    await expect(page.getByRole('grid', { name: 'Comics' }).getByRole('link')).toHaveCount(5)
    const names = await named(page)
    expect(names.length, `${width} px`).toBe(5)
    for (const name of names) {
      const at = `${name.text} at ${width} px`
      // The start of the name: all of a short one, and three ems or so of a long one.
      expect.soft(name.shows, at).toBeGreaterThanOrEqual(Math.min(name.of, name.least) * 0.85 - 1)
      if (!name.cut) continue
      cuts += 1
      expect.soft(name.ellipsis, at).toBe('ellipsis')
      if (name.inTitle) {
        expect.soft(name.ownLine, `${at}: numbers cut beside the name`).toBe(true)
      } else {
        expect.soft(name.shows, `${at}: numbers cut too soon`).toBeLessThanOrEqual(name.least + 2)
      }
    }
  }
  // Some had to be, or the rest has shown nothing.
  expect(cuts).toBeGreaterThan(0)
})
