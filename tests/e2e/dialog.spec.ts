import { addLibrary, expect, type Page, setUp, test } from '../../web/e2e/fixtures.ts'

/** How far the page has moved after wheeling where the pointer is. */
async function wheel(page: Page, x: number, y: number): Promise<number> {
  await page.mouse.move(x, y)
  for (let turn = 0; turn < 5; turn++) await page.mouse.wheel(0, 200)
  // A wheel scroll is not over when the call returns.
  await page.waitForTimeout(500)
  return page.evaluate(() => window.scrollY)
}

test('the page behind a dialog stays where it is', async ({ page, server }) => {
  await server.start('first-run')
  await page.goto(server.url)
  await setUp(page, server)
  await addLibrary(page, server, 'comics')
  // Short enough that the page has somewhere to scroll to.
  await page.setViewportSize({ width: 800, height: 300 })
  await page.goto(server.url)
  await page.getByRole('button', { name: 'Remove' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  const before = await page.evaluate(() => window.scrollY)
  const box = (await dialog.boundingBox())!

  expect(await wheel(page, 10, 10)).toBe(before)
  expect(await wheel(page, box.x + box.width / 2, box.y + box.height / 2)).toBe(before)

  // And goes on as before once it is closed.
  await dialog.getByRole('button', { name: 'Keep library' }).click()
  await page.evaluate(() => window.scrollTo(0, 0))
  expect(await wheel(page, 10, 10)).toBeGreaterThan(0)
})
