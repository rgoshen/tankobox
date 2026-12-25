/** The list view: what only a browser that lays the page out can show. */
import { addLibrary, expect, type Page, setUp, test } from '../../web/e2e/fixtures.ts'

const top = async (page: Page, selector: string) =>
  (await page.locator(selector).boundingBox())!

test('the headers stay in view, and no row is left behind them', async ({ page, server }) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 1100, height: 420 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const grid = page.getByRole('grid', { name: 'Comics' })
  const links = grid.getByRole('link')
  await expect(links.first()).toBeVisible()
  await expect(grid).toHaveAttribute('aria-rowcount', '13')
  const header = page.locator('.virtual-head')

  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await expect.poll(async () => (await header.boundingBox())!.y).toBeLessThanOrEqual(1)

  // Up the list by the keys: each row comes out from under the headers.
  await links.first().focus()
  await page.keyboard.press('Control+End')
  for (let step = 0; step < 11; step++) {
    await page.keyboard.press('ArrowUp')
    await expect
      .poll(async () => (await top(page, 'a[tabindex="0"]')).y)
      .toBeGreaterThanOrEqual((await top(page, '.virtual-head')).height - 1)
  }

  // Sorting from the header draws the list anew, and the button keeps the focus.
  const added = page.getByRole('button', { name: 'Date added' })
  await added.click()
  await expect(page).toHaveURL(/sort=added/)
  await expect(added).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/order=asc/)
  await expect(added).toBeFocused()

  // The whole row opens its comic, not the title alone.
  // In the middle of the row, which is the status's column.
  await page.locator('.virtual-body [role="row"]').first().click()
  await expect(page).toHaveURL(/\/comics\/\d+$/)
  await page.goBack()
  await grid.locator('time').first().click()
  await expect(page).toHaveURL(/\/comics\/\d+$/)
})

test('on a phone the list fits, with the status and date under each comic', async ({ page, server }) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 360, height: 640 })

  await page.goto(`${server.url}/libraries/${library}?view=list&sort=added`)

  await expect(page.getByRole('columnheader')).toHaveCount(3)
  await expect(page.getByRole('grid').getByRole('link')).not.toHaveCount(0)
  const wide = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  expect(await wide()).toBeLessThanOrEqual(0)
  // Each part of a row is inside it.
  const inside = await page.locator('.virtual-body [role="row"]').evaluateAll((rows) =>
    rows.every((row) =>
      [...row.children].every((cell) => {
        const box = cell.getBoundingClientRect()
        const around = row.getBoundingClientRect()
        return box.top >= around.top - 1 && box.bottom <= around.bottom + 1
      }),
    ),
  )
  expect(inside).toBe(true)
  // The status and the date share the line under the comic.
  const boxOf = async (part: string) =>
    (await page.locator(`.virtual-body [role="row"] ${part}`).first().boundingBox())!
  const parts = ['.cell-comic', '.cell-state', '.cell-fact']
  const [comic, status, date] = await Promise.all(parts.map(boxOf))
  expect(status!.y).toBeGreaterThanOrEqual(comic!.y + comic!.height - 1)
  expect(date!.y).toBeLessThan(status!.y + status!.height)
  expect(date!.x).toBeGreaterThanOrEqual(status!.x + status!.width - 1)
})

test('a sort that fails leaves the focus on the way to try again', async ({ page, server }) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const links = page.getByRole('grid', { name: 'Comics' }).getByRole('link')
  await expect(links).toHaveCount(12)
  await page.route('**/api/comics?*', (route) =>
    route.fulfill({ status: 500, json: { detail: 'No.' } }),
  )

  const added = page.getByRole('button', { name: 'Date added' })
  const again = page.getByRole('button', { name: 'Try again' })
  await added.focus()
  await page.keyboard.press('Enter')
  await expect(again).toBeFocused()
  // Failing still, it has the focus again.
  await page.keyboard.press('Enter')
  await expect(again).toBeFocused()

  await page.unroute('**/api/comics?*')
  await page.keyboard.press('Enter')
  await expect(added).toBeFocused()
  await expect(links).toHaveCount(12)
})
