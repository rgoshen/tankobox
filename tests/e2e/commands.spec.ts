import { expect, type Page, test, USERNAME } from '../../web/e2e/fixtures.ts'

const LOGS = 'docker logs tankobox'
const RESET = 'docker exec -it tankobox tankobox reset-password'

// As over plain HTTP at a home address, where a browser offers no clipboard.
const withoutClipboard = () =>
  Object.defineProperty(Navigator.prototype, 'clipboard', { get: () => undefined })

/** The whole command is in view, and the button is big enough to touch. */
async function allInView(page: Page, command: string): Promise<void> {
  const box = page.locator('.command', { hasText: command })
  await expect(box.locator('pre')).toBeVisible()
  const hidden = await box
    .locator('pre')
    .evaluate((pre) => [pre.scrollWidth - pre.clientWidth, pre.scrollHeight - pre.clientHeight])
  expect(hidden).toEqual([0, 0])
  const page_ = page.locator('html')
  expect(await page_.evaluate((html) => html.scrollWidth - html.clientWidth)).toBe(0)
  const button = (await box.getByRole('button', { name: 'Copy' }).boundingBox())!
  expect(Math.min(button.width, button.height)).toBeGreaterThanOrEqual(44)
  // The button is in the box, and the text never runs under it.
  const around = (await box.locator('.command-box').boundingBox())!
  const text = (await box.locator('pre').boundingBox())!
  expect(text.x + text.width).toBeLessThanOrEqual(button.x)
  expect(button.x + button.width).toBeLessThanOrEqual(around.x + around.width)
  expect(button.y).toBeGreaterThanOrEqual(around.y)
  expect(button.y + button.height).toBeLessThanOrEqual(around.y + around.height)
}

/** Presses Copy, then pastes into an empty box to see what the clipboard holds. */
async function copyAndPaste(page: Page, command: string): Promise<string> {
  const box = page.locator('.command', { hasText: command })
  await box.getByRole('button', { name: 'Copy' }).click()
  await expect(box.getByRole('status')).toHaveText('Copied')
  await page.evaluate(() => {
    const paste = document.createElement('textarea')
    paste.setAttribute('aria-label', 'Pasted')
    document.body.append(paste)
  })
  const pasted = page.getByRole('textbox', { name: 'Pasted' })
  await pasted.focus()
  await page.keyboard.press('ControlOrMeta+V')
  const value = await pasted.inputValue()
  await pasted.evaluate((element) => element.remove())
  return value
}

test('the commands can be read at 320 px and copied, with or without a clipboard', async ({
  page,
  context,
  server,
}) => {
  await server.start('first-run')
  await page.setViewportSize({ width: 320, height: 640 })
  await page.goto(server.url)
  await allInView(page, LOGS)
  expect(await copyAndPaste(page, LOGS)).toBe(LOGS)

  await page.getByLabel('Setup code').fill(server.setupCode())
  await page.getByLabel('Username').fill(USERNAME)
  await page.getByLabel('Password').fill(server.password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Where is your library?' })).toBeVisible()
  await context.clearCookies()

  const plain = await context.newPage()
  await plain.addInitScript(withoutClipboard)
  await plain.setViewportSize({ width: 320, height: 640 })
  await plain.goto(`${server.url}/login`)
  await plain.getByText('Forgot the password?').click()
  expect(await plain.evaluate(() => typeof navigator.clipboard)).toBe('undefined')
  await allInView(plain, RESET)
  expect(await copyAndPaste(plain, RESET)).toBe(RESET)
  await plain.screenshot({ path: test.info().outputPath('login-320.png'), fullPage: true })
  if (process.env.TANKOBOX_SHOTS) {
    // Once the tick has gone.
    await expect(plain.locator('.command [data-icon="copy"]')).toBeVisible()
    const name = `${process.env.TANKOBOX_SHOTS}/command-box-${test.info().project.name}.png`
    await plain.screenshot({ path: name, fullPage: true })
    await plain.setViewportSize({ width: 1280, height: 800 })
    await plain.screenshot({ path: name.replace('.png', '-wide.png'), fullPage: true })
  }
})
