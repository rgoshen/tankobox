import { addLibrary, expect, setUp, test, where } from '../../web/e2e/fixtures.ts'

test('a finished comic is in progress when read again, and each end is kept', async ({
  page,
  server,
}) => {
  await server.start('move')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.goto(`${server.url}/libraries/${library}`)
  await page.getByRole('grid', { name: 'Comics' }).getByRole('link').first().click()
  const progress = page.getByTestId('progress')
  const history = page.getByRole('region', { name: 'Reading history' })

  await page.getByRole('link', { name: 'Read', exact: true }).click()
  await expect(where(page)).toHaveText('Page 1 of 5')
  await page.keyboard.press('End')
  await page.keyboard.press('Escape')
  await expect(progress).toHaveText('Read')
  await expect(history).toContainText('Read once')

  await page.getByRole('link', { name: 'Read again' }).click()
  await expect(where(page)).toHaveText('Page 1 of 5')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Escape')
  await expect(progress).toHaveText('Page 2 of 5')
  await expect(history).toContainText('Read once')

  await page.getByRole('link', { name: 'Continue on page 2' }).click()
  await expect(where(page)).toHaveText('Page 2 of 5')
  // Gone at once, as a closed tab would be: the end is saved as the page goes.
  await page.keyboard.press('End')
  await expect(where(page)).toHaveText('Page 5 of 5')
  await page.reload()
  await expect(where(page)).toHaveText('Page 5 of 5')
  await page.keyboard.press('Escape')
  await expect(progress).toHaveText('Read')
  await expect(history).toContainText('Read 2 times')
  await expect(history.getByRole('time')).toHaveCount(2)
})
