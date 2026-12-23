import axe from 'axe-core'
import { expect } from 'vitest'

/** Fails on any WCAG problem axe can find without drawing the page. Contrast is checked on the
 * theme's colours instead, in theme.test.ts. */
export async function expectNoViolations(): Promise<void> {
  document.documentElement.lang = 'en'
  const { violations } = await axe.run(document, {
    rules: { 'color-contrast': { enabled: false } },
  })
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(' ')}`)).toEqual([])
}
