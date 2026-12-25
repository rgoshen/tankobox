import { expect, type Page, test, USERNAME } from '../../web/e2e/fixtures.ts'

// A headless browser gives no focus of its own to a tab brought to the front.
const comeBack = async (page: Page) => {
  await page.bringToFront()
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
}

test('a second tab left on setup follows once the account is made in the first', async ({
  page,
  context,
  server,
}) => {
  await server.start('first-run')
  await page.goto(server.url)
  const other = await context.newPage()
  await other.goto(server.url)
  await other.getByLabel('Setup code').fill(server.setupCode())

  await page.getByLabel('Setup code').fill(server.setupCode())
  await page.getByLabel('Username').fill(USERNAME)
  await page.getByLabel('Password').fill(server.password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Where is your library?' })).toBeVisible()

  await comeBack(other)

  await expect(other.getByRole('heading', { name: 'Libraries' })).toBeVisible()
})
