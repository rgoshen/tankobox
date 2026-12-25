import { expect, test, USERNAME, where } from '../../web/e2e/fixtures.ts'

test('first run: code, admin, add library, scan, open a comic, read to the end', async ({
  page,
  server,
}) => {
  await server.start('first-run')

  await page.goto(server.url)
  await expect(page.getByRole('heading', { name: 'Create your admin account' })).toBeVisible()
  await page.getByLabel('Setup code').fill(server.setupCode())
  await page.getByLabel('Username').fill(USERNAME)
  await page.getByLabel('Password').fill(server.password)
  await page.getByRole('button', { name: 'Create account' }).click()

  await page.getByRole('button', { name: 'On this computer' }).click()
  await page.getByRole('option', { name: 'comics' }).click()
  await page.getByRole('button', { name: 'Use “comics”' }).click()
  await expect(page.getByRole('radio', { name: 'Comics', exact: true })).toBeChecked()
  await page.getByLabel('Name').fill('Invented')
  await page.getByRole('button', { name: 'Add library' }).click()

  const card = page.getByRole('article', { name: 'Invented' })
  await expect(card).toContainText('The last scan finished.')
  await expect(card).toContainText('1 comic in')
  // The library is mounted read-only, and Tankobox says so.
  await expect(card).toContainText('Read-only.')
  await card.getByRole('link', { name: 'Browse comics' }).click()

  await page.getByRole('grid', { name: 'Comics' }).getByRole('link').click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Invented Comic')
  await expect(page.getByTestId('progress')).toHaveText('Not read yet')
  await page.getByRole('link', { name: 'Read', exact: true }).click()

  await expect(where(page)).toHaveText('Page 1 of 3')
  await expect(page.getByRole('img', { name: 'Page 1' })).toBeVisible()
  await page.keyboard.press('ArrowRight')
  await expect(page.getByRole('img', { name: 'Page 2' })).toBeVisible()
  // Pages are counted from 0 here: this is the save of the last one.
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/progress') && response.request().method() === 'PUT' &&
      (response.request().postDataJSON() as { page: number }).page === 2,
  )
  await page.keyboard.press('ArrowRight')
  await expect(page.getByRole('img', { name: 'Page 3' })).toBeVisible()
  await expect(where(page)).toHaveText('Page 3 of 3')
  await page.keyboard.press('ArrowRight')
  await expect(where(page)).toHaveText('Page 3 of 3. End of comic.')

  expect((await saved).ok()).toBe(true)

  await page.getByRole('link', { name: 'Close' }).click()
  // Reloading before the comic's page is there would reload the reader.
  await expect(page.getByTestId('progress')).toBeVisible()
  // Loaded afresh, so that it is what the server holds.
  await page.reload()
  await expect(page.getByTestId('progress')).toHaveText('Read')
})
