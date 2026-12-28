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
