import { AxeBuilder, expect, setUp, test } from '../../web/e2e/fixtures.ts'

test('comics put straight into the folder mounted at /libraries can be added', async ({
  page,
  server,
}) => {
  await server.start('flat', { mountAt: '/libraries' })
  await setUp(page, server)

  await page.goto(`${server.url}/add`)
  await page.getByRole('button', { name: 'On this computer' }).click()
  await expect(page.getByRole('listbox', { name: 'Folders' })).toBeFocused()
  const whole = page.getByRole('button', { name: 'Use the whole libraries folder' })
  await expect(whole).toBeEnabled()
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(violations).toEqual([])
  // Pressed with the key, not the pointer. WebKit leaves buttons out of the Tab order.
  await whole.press('Enter')

  await expect(page.getByLabel('Name')).toHaveValue('Library')
  await expect(page.getByText('Folder: Libraries folder')).toBeVisible()
  await page.getByRole('button', { name: 'Add library' }).click()

  const card = page.getByRole('article', { name: 'Library' })
  await expect(card).toContainText('The last scan finished.')
  await expect(card).toContainText('12 comics in the libraries folder')
})
