/** Where a list is found again after a reload or Back: only a laid-out page has a heading above it. */
import { addLibrary, expect, type Page, setUp, test } from '../../web/e2e/fixtures.ts'

const scrolled = (page: Page) => page.evaluate(() => Math.round(window.scrollY))

/** The list is drawn, and has had time to put itself where it was. */
async function settled(page: Page) {
  await expect(page.getByRole('grid', { name: 'Comics' }).getByRole('link').first()).toBeVisible()
  await page.waitForTimeout(500)
}

for (const view of ['covers', 'list'] as const) {
  test(`the ${view} view is found where it was left`, async ({ page, server }) => {
    await server.start('flat')
    await setUp(page, server)
    const library = await addLibrary(page, server, 'comics')
    await page.setViewportSize({ width: 500, height: 420 })
    await page.goto(`${server.url}/libraries/${library}${view === 'list' ? '?view=list' : ''}`)
    await settled(page)

    // Not scrolled, with the heading half out of view, and far down.
    for (const at of [0, 100, 600]) {
      // The page hears of a scroll only with the next frame, later than `scrollY` moves. No
      // person can reload in between, but a test can, and Linux's WebKit then has it do so.
      await page.evaluate(
        (to) =>
          new Promise((drawn) => {
            window.scrollTo(0, to)
            requestAnimationFrame(() => requestAnimationFrame(drawn))
          }),
        at,
      )
      await expect.poll(() => scrolled(page)).toBe(at)

      await page.reload()
      await settled(page)
      expect.soft(await scrolled(page), `after a reload at ${at}`).toBe(at)

      // Pressed from the page's own script, which scrolls nothing first.
      await page
        .getByRole('grid', { name: 'Comics' })
        .getByRole('link')
        .first()
        .evaluate((link: HTMLElement) => link.click())
      await expect(page).toHaveURL(/\/comics\/\d+$/)
      await page.goBack()
      await settled(page)
      expect.soft(await scrolled(page), `after Back at ${at}`).toBe(at)
    }
  })
}
