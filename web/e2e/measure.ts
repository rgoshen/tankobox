/** What more than one browser test asks of the page as it has been laid out. */
import type { Page } from '@playwright/test'

/** Every element asked for that has more in it than it shows. */
export const cut = (page: Page, selector: string) =>
  page.locator(selector).evaluateAll((elements) =>
    elements
      .filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1)
      .map((e) => e.textContent),
  )

/** What is under the pointer in the middle of an element: the link it is part of, and the text
 * shown on hover, which is that of the nearest element that has one. */
export const under = (page: Page, selector: string) =>
  page.locator(selector).first().evaluate((element) => {
    // Only what is in the window can be pointed at.
    element.scrollIntoView({ block: 'center' })
    const box = element.getBoundingClientRect()
    const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)!
    return {
      link: hit.closest('a')?.getAttribute('href') ?? null,
      hover: hit.closest('[title]')?.getAttribute('title') ?? null,
    }
  })

/** The spacing a reader may set for themselves (WCAG 1.4.12), which widens any font. */
export const SPACED = '*, *::before, *::after { letter-spacing: 0.12em !important; word-spacing: 0.16em !important }'

/** Adds a rule through the style sheet's own object, which the content security policy allows,
 * and waits out the two frames in which the page hears of it and draws itself again. */
export async function addRule(page: Page, rule: string): Promise<void> {
  await page.evaluate((added) => {
    const sheet = document.styleSheets[0]!
    sheet.insertRule(added, sheet.cssRules.length)
  }, rule)
  await page.evaluate(
    () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))),
  )
}
