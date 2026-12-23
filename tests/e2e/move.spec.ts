import { mkdirSync, renameSync } from 'node:fs'
import path from 'node:path'

import { addLibrary, expect, setUp, test, where } from '../../web/e2e/fixtures.ts'

test('moving a file on disk and rescanning keeps progress', async ({ page, server }) => {
  await server.start('move')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')

  await page.goto(`${server.url}/libraries/${library}`)
  await page.getByRole('grid', { name: 'Comics' }).getByRole('link').first().click()
  await expect(page.getByRole('definition').filter({ hasText: 'Series A/' })).toHaveText(
    'Series A/Invented 001.cbz',
  )
  const address = page.url()
  await page.getByRole('link', { name: 'Read', exact: true }).click()
  await expect(where(page)).toHaveText('Page 1 of 5')
  await page.keyboard.press('ArrowRight')
  await expect(where(page)).toHaveText('Page 2 of 5')
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/progress') && response.request().method() === 'PUT' &&
      (response.request().postDataJSON() as { page: number }).page === 2,
  )
  await page.keyboard.press('ArrowRight')
  expect((await saved).ok()).toBe(true)

  // Another folder and another name, as someone tidying up would do.
  mkdirSync(path.join(server.library, 'Elsewhere'), { mode: 0o755 })
  renameSync(
    path.join(server.library, 'Series A/Invented 001.cbz'),
    path.join(server.library, 'Elsewhere/Renamed 001.cbz'),
  )

  await page.goto(server.url)
  const card = page.getByRole('article', { name: 'Invented' })
  await card.getByRole('button', { name: 'Scan now' }).click()
  await expect(card.getByRole('status').filter({ hasText: 'finished' })).toHaveText(
    'Scan of Invented finished.',
  )
  // Moved, not one gone and one new.
  await expect(card).toContainText('2 comics in')
  await expect(card).not.toContainText('no longer in')

  await page.goto(address)
  await expect(page.getByRole('definition').filter({ hasText: 'Elsewhere/' })).toHaveText(
    'Elsewhere/Renamed 001.cbz',
  )
  await expect(page.getByTestId('progress')).toHaveText('Page 3 of 5')
  await page.getByRole('link', { name: 'Continue on page 3' }).click()
  await expect(where(page)).toHaveText('Page 3 of 5')
  await expect(page.getByRole('img', { name: 'Page 3' })).toBeVisible()
})
