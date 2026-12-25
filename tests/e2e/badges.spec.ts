/** The icon on each cover: where it sits is something only a browser that draws can show. */
import { addLibrary, expect, setUp, test } from '../../web/e2e/fixtures.ts'

const HEADERS = { 'X-Tankobox': '1' }

test('every cover has its icon in the same corner, clear of the edges', async ({
  page,
  server,
}) => {
  await server.start('shelf')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  const answer = await page.request.get(`${server.url}/api/comics`)
  const listed = (await answer.json()) as { items: { id: number }[] }
  const [once, often, part] = listed.items.map((item) => item.id) as [number, number, number]
  const save = (id: number, data: object) =>
    page.request.put(`${server.url}/api/comics/${id}/progress`, { data, headers: HEADERS })
  await save(once, { page: 3, finished: true })
  for (let reading = 0; reading < 3; reading++) {
    await save(often, { page: 0, finished: false })
    await save(often, { page: 3, finished: true })
  }
  await save(part, { page: 1 })

  for (const size of [
    { width: 1200, height: 900 },
    { width: 360, height: 800 },
  ]) {
    await page.setViewportSize(size)
    await page.goto(`${server.url}/libraries/${library}`)
    const cells = page.getByRole('grid', { name: 'Comics' }).getByRole('link')
    await expect(cells.first()).toBeVisible()
    await expect(cells.nth(0).locator('.badge')).toHaveText('1Read once')
    await expect(cells.nth(1).locator('.badge')).toHaveText('3Read 3 times')
    await expect(cells.nth(2).locator('.badge')).toHaveAttribute('data-status', 'in_progress')
    await expect(cells.nth(2)).toHaveAccessibleName('Invented Comic #3 Page 2 of 4')
    await expect(cells.nth(3).locator('.badge')).toHaveAttribute('data-status', 'unread')

    for (let index = 0; index < 4; index++) {
      const cover = (await cells.nth(index).locator('.cover').boundingBox())!
      const badge = (await cells.nth(index).locator('.badge').boundingBox())!
      expect(badge.y - cover.y).toBeCloseTo(4, 0)
      expect(cover.x + cover.width - (badge.x + badge.width)).toBeCloseTo(4, 0)
      expect(badge.height).toBeCloseTo(24, 0)
      expect(badge.width).toBeLessThan(cover.width / 2)
    }
  }
})
