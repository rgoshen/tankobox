import {
  addLibrary,
  AxeBuilder,
  expect,
  type Page,
  setUp,
  test,
  where,
} from '../../web/e2e/fixtures.ts'

/** Fails on a serious or critical finding. Lesser ones are listed in the report. */
async function check(page: Page, name: string): Promise<void> {
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const found = violations.map((violation) => ({
    rule: violation.id,
    impact: violation.impact,
    at: violation.nodes.map((node) => node.target.join(' ')),
  }))
  const serious = found.filter(({ impact }) => impact === 'serious' || impact === 'critical')
  if (found.length > serious.length) {
    test.info().annotations.push({ type: `axe ${name}`, description: JSON.stringify(found) })
  }
  expect.soft(serious, `serious axe violations on the ${name} page`).toEqual([])
}

test('no serious axe violations on setup, library, comic and reader pages', async ({
  page,
  server,
}) => {
  await server.start('manga')
  await page.goto(server.url)
  await expect(page.getByRole('heading', { name: 'Create your admin account' })).toBeVisible()
  await check(page, 'setup')

  await setUp(page, server)
  const library = await addLibrary(page, server, 'manga')

  await page.goto(server.url)
  await expect(page.getByRole('article', { name: 'Invented' })).toContainText(
    'The last scan finished.',
  )
  await check(page, 'libraries')

  await page.goto(`${server.url}/libraries/${library}`)
  const cell = page.getByRole('grid', { name: 'Comics' }).getByRole('link')
  await expect(cell.locator('img:not(.unseen)')).toBeVisible()
  await check(page, 'library')

  await page.goto(`${server.url}/libraries/${library}?view=list`)
  await expect(page.getByRole('columnheader').first()).toBeVisible()
  await check(page, 'list')
  await page.goto(`${server.url}/libraries/${library}`)
  await expect(cell.locator('img:not(.unseen)')).toBeVisible()

  await cell.click()
  await expect(page.getByRole('link', { name: 'Read', exact: true })).toBeVisible()
  await expect(page.locator('.comic img:not(.unseen)')).toBeVisible()
  await check(page, 'comic')

  await page.getByRole('link', { name: 'Read', exact: true }).click()
  await expect(where(page)).toHaveText('Page 1 of 6')
  await expect(page.getByRole('img', { name: 'Page 1' })).toBeVisible()
  await check(page, 'reader')
})
