import { addLibrary, expect, setUp, signIn, test, where } from '../../web/e2e/fixtures.ts'

test('manga library reads right to left and resumes where it stopped', async ({
  page,
  server,
  browser,
}) => {
  await server.start('manga')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'manga')

  await page.goto(`${server.url}/libraries/${library}`)
  await page.getByRole('grid', { name: 'Comics' }).getByRole('link').click()
  await page.getByRole('link', { name: 'Read', exact: true }).click()
  await expect(where(page)).toHaveText('Page 1 of 6')
  await expect(page.getByRole('button', { name: 'Right to left' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  // Next is on the left, where a manga is turned.
  const next = await page.getByRole('button', { name: 'Next page' }).boundingBox()
  const previous = await page.getByRole('button', { name: 'Previous page' }).boundingBox()
  expect(next!.x).toBeLessThan(previous!.x)

  // The left arrow goes on, and the right arrow goes back.
  await page.keyboard.press('ArrowLeft')
  await expect(where(page)).toHaveText('Page 2 of 6')
  await page.keyboard.press('ArrowRight')
  await expect(where(page)).toHaveText('Page 1 of 6')
  await page.keyboard.press('ArrowLeft')
  await expect(where(page)).toHaveText('Page 2 of 6')

  // So does a click on the left of the page.
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/progress') && response.request().method() === 'PUT' &&
      (response.request().postDataJSON() as { page: number }).page === 2,
  )
  const size = page.viewportSize()!
  await page.mouse.click(size.width / 10, size.height / 2)
  await expect(page.getByRole('img', { name: 'Page 3' })).toBeVisible()
  expect((await saved).ok()).toBe(true)

  // Another browser has only what the server holds.
  const context = await browser.newContext()
  const other = await context.newPage()
  await signIn(other, server)
  await other.goto(`${server.url}/libraries/${library}`)
  await other.getByRole('grid', { name: 'Comics' }).getByRole('link').click()
  await other.getByRole('link', { name: 'Continue on page 3' }).click()
  await expect(where(other)).toHaveText('Page 3 of 6')
  await expect(other.getByRole('img', { name: 'Page 3' })).toBeVisible()

  // Side by side, the earlier of two pages is on the right.
  await other.getByRole('button', { name: 'Two pages' }).click()
  await expect(where(other)).toHaveText('Pages 2 and 3 of 6')
  const second = await other.getByRole('img', { name: 'Page 2' }).boundingBox()
  const third = await other.getByRole('img', { name: 'Page 3' }).boundingBox()
  expect(third!.x).toBeLessThan(second!.x)
  await context.close()
})
