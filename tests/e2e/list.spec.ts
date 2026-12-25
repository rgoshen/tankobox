/** The list view: what only a browser that lays the page out can show. */
import { rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { addLibrary, expect, type Page, setUp, test } from '../../web/e2e/fixtures.ts'

const top = async (page: Page, selector: string) =>
  (await page.locator(selector).boundingBox())!

test('the headers stay in view, and no row is left behind them', async ({ page, server }) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 1100, height: 420 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const grid = page.getByRole('grid', { name: 'Comics' })
  const links = grid.getByRole('link')
  await expect(links.first()).toBeVisible()
  await expect(grid).toHaveAttribute('aria-rowcount', '13')
  const header = page.locator('.virtual-head')

  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await expect.poll(async () => (await header.boundingBox())!.y).toBeLessThanOrEqual(1)

  // Up the list by the keys: each row comes out from under the headers.
  await links.first().focus()
  await page.keyboard.press('Control+End')
  for (let step = 0; step < 11; step++) {
    await page.keyboard.press('ArrowUp')
    await expect
      .poll(async () => (await top(page, 'a[tabindex="0"]')).y)
      .toBeGreaterThanOrEqual((await top(page, '.virtual-head')).height - 1)
  }

  // Sorting from the header draws the list anew, and the button keeps the focus.
  const added = page.getByRole('button', { name: 'Date added' })
  await added.click()
  await expect(page).toHaveURL(/sort=added&order=asc/)
  await expect(added).toBeFocused()
  // Down, which is how dates go unless said otherwise, and then off.
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/sort=added$/)
  await expect(added).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).not.toHaveURL(/sort=/)
  await expect(added).toBeFocused()

  // The whole row opens its comic, not the title alone.
  // Wherever in the row the press lands.
  await page.locator('.virtual-body [role="row"]').first().click()
  await expect(page).toHaveURL(/\/comics\/\d+$/)
  await page.goBack()
  await grid.locator('time').first().click()
  await expect(page).toHaveURL(/\/comics\/\d+$/)
})

test('on a phone the list fits, with the status and date under each comic', async ({ page, server }) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 360, height: 640 })

  await page.goto(`${server.url}/libraries/${library}?view=list&sort=added`)

  await expect(page.getByRole('columnheader')).toHaveCount(3)
  await expect(page.getByRole('grid').getByRole('link')).not.toHaveCount(0)
  const wide = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  expect(await wide()).toBeLessThanOrEqual(0)
  // Each part of a row is inside it.
  const inside = await page.locator('.virtual-body [role="row"]').evaluateAll((rows) =>
    rows.every((row) =>
      [...row.children].every((cell) => {
        const box = cell.getBoundingClientRect()
        const around = row.getBoundingClientRect()
        return box.top >= around.top - 1 && box.bottom <= around.bottom + 1
      }),
    ),
  )
  expect(inside).toBe(true)
  // The status and the date share the line under the comic.
  const boxOf = async (part: string) =>
    (await page.locator(`.virtual-body [role="row"] ${part}`).first().boundingBox())!
  const parts = ['.cell-comic', '.cell-state', '.cell-fact']
  const [comic, status, date] = await Promise.all(parts.map(boxOf))
  expect(status!.y).toBeGreaterThanOrEqual(comic!.y + comic!.height - 1)
  expect(date!.y).toBeLessThan(status!.y + status!.height)
  expect(date!.x).toBeGreaterThanOrEqual(status!.x + status!.width - 1)
})

/** The numbers of the rows that are wholly in view, under the header. */
const whole = (page: Page) =>
  page.evaluate(() => {
    const head = document.querySelector('.virtual-head')!.getBoundingClientRect().bottom
    return [...document.querySelectorAll('.virtual-body [role="row"]')]
      .filter((row) => {
        const box = row.getBoundingClientRect()
        return box.top >= head - 1 && box.bottom <= window.innerHeight + 1
      })
      .map((row) => Number(row.getAttribute('aria-rowindex')))
  })

test('paging down and up shows every comic whole', async ({ page, server }) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  // A height at which the header takes a whole row's place.
  await page.setViewportSize({ width: 1100, height: 270 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const links = page.getByRole('grid', { name: 'Comics' }).getByRole('link')
  await expect(links.first()).toBeVisible()
  await links.first().focus()

  for (const [key, last] of [
    ['PageDown', 13],
    ['PageUp', 2],
  ] as const) {
    const seen = new Set<number>()
    // From the first or last comic, at the edge of the list.
    await page.waitForTimeout(200)
    for (const row of await whole(page)) seen.add(row)
    for (let press = 0; press < 12; press++) {
      await page.keyboard.press(key)
      await page.waitForTimeout(200)
      for (const row of await whole(page)) seen.add(row)
    }
    await expect(page.locator(`[aria-rowindex="${last}"] a`)).toBeFocused()
    expect([...seen].sort((a, b) => a - b), key).toEqual(Array.from({ length: 12 }, (_, i) => i + 2))
  }
})

/** Where each header and its indicator are. */
const places = (page: Page) =>
  page.locator('.virtual-head > div, .sort-mark').evaluateAll((elements) =>
    elements.map((element) => {
      const { x, y, width, height } = element.getBoundingClientRect()
      return [x, y, width, height].map(Math.round)
    }),
  )

/** Each header that sorts, as its indicator is painted. */
const indicators = (page: Page) =>
  page.locator('.virtual-head button').evaluateAll((buttons) =>
    buttons.map((button) => ({
      header: button.textContent,
      triangles: [...button.querySelectorAll('polygon')].map((triangle) => {
        const paint = getComputedStyle(triangle)
        const text = getComputedStyle(button).color
        return [
          triangle.dataset.way,
          paint.stroke === text ? 'edged' : paint.stroke,
          paint.fill === 'none' ? 'hollow' : paint.fill === text ? 'solid' : paint.fill,
          triangle.getBoundingClientRect().width >= (paint.fill === 'none' ? 7 : 8.5)
            ? 'seen'
            : 'small',
        ].join(' ')
      }),
    })),
  )

test('the indicator shows which way, and nothing moves as it changes', async ({ page, server }) => {
  await server.start('titled')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  await expect(page.getByRole('grid').getByRole('link')).toHaveCount(6)

  const both = ['up edged hollow seen', 'down edged hollow seen']
  /** What each header shows: the ways of those sorted, with their numbers where several. */
  const sorted = (ways: Record<string, string>) => {
    const several = Object.keys(ways).length > 1
    return ['Title', 'Series', 'Status changed', 'Last read', 'Date added'].map((name) => {
      const place = Object.keys(ways).indexOf(name) + 1
      return {
        header:
          name +
          (several && place ? String(place) : '') +
          (place > 1 ? `, sorted ${ways[name] === 'up' ? 'a' : 'de'}scending, sort ${place}` : ''),
        triangles: ways[name] ? [`${ways[name]} edged solid seen`] : both,
      }
    })
  }
  await expect.poll(() => indicators(page)).toEqual(sorted({}))
  const before = await places(page)
  const title = page.getByRole('button', { name: /^Title/ })
  const added = page.getByRole('button', { name: /^Date added/ })
  // Nothing moves, whatever is sorted and however many numbers there are.
  for (const [button, ways] of [
    [title, { Title: 'up' }],
    [title, { Title: 'down' }],
    [added, { Title: 'down', 'Date added': 'up' }],
  ] as const) {
    await button.click()
    await expect.poll(() => indicators(page)).toEqual(sorted(ways))
    await expect(button).toBeFocused()
    await expect.poll(() => places(page)).toEqual(before)
  }

  // In the system's own colours it is drawn still, as the text is.
  await page.emulateMedia({ forcedColors: 'active' })
  expect(await indicators(page)).toEqual(sorted({ Title: 'down', 'Date added': 'up' }))

  // A reload keeps them, and so does coming back.
  await page.reload()
  await expect.poll(() => indicators(page)).toEqual(sorted({ Title: 'down', 'Date added': 'up' }))
  await page.getByRole('grid').getByRole('link').first().click()
  await expect(page).toHaveURL(/\/comics\/\d+$/)
  await page.goBack()
  await expect.poll(() => indicators(page)).toEqual(sorted({ Title: 'down', 'Date added': 'up' }))
})

/** Every element asked for that has more in it than it shows. */
const cut = (page: Page, selector: string) =>
  page.locator(selector).evaluateAll((elements) =>
    elements
      .filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1)
      .map((e) => e.textContent),
  )

/** Comics with titles of their own and without, a long title and series, two part read, one
 * whose file is gone, which was part read, and one whose file can't be opened. */
async function troubled(page: Page, server: Parameters<typeof setUp>[1]) {
  await server.start('titled')
  const name = (n: number) => path.join(server.library, `Invented Comic 00${n}.cbz`)
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  const answer = await page.request.get(`${server.url}/api/comics?limit=20`)
  const { items } = (await answer.json()) as { items: { id: number; file_name: string }[] }
  const headers = { 'X-Tankobox': '1' }
  for (const item of items.filter((i) => /002|003|004/.test(i.file_name))) {
    await page.request.put(`${server.url}/api/comics/${item.id}/progress`, {
      data: { page: 1 },
      headers,
    })
  }
  rmSync(name(3), { force: true })
  await page.request.post(`${server.url}/api/libraries/${library}/scan`, { headers })
  await expect
    .poll(async () => {
      const now = await page.request.get(`${server.url}/api/comics?status=missing`)
      return ((await now.json()) as { total: number }).total
    })
    .toBe(1)
  writeFileSync(name(5), 'not a comic')
  // A damaged file may be a copy still arriving, so it takes a second scan to be believed.
  await expect
    .poll(
      async () => {
        await page.request.post(`${server.url}/api/libraries/${library}/scan`, { headers })
        const now = await page.request.get(`${server.url}/api/comics?status=unreadable`)
        return ((await now.json()) as { total: number }).total
      },
      { intervals: [2000] },
    )
    .toBe(1)
  return library
}

/** The headers whose words or indicator reach into the next header's. */
const overlapping = (page: Page) =>
  page.locator('.virtual-head > div').evaluateAll((headers) => {
    const boxes = headers.map((header) => {
      const words = document.createRange()
      words.selectNodeContents(header.querySelector('button > span') ?? header)
      return { name: header.textContent, box: words.getBoundingClientRect() }
    })
    return boxes
      .filter(({ box }, n) => n > 0 && box.left < boxes[n - 1]!.box.right)
      .map(({ name }) => name)
  })

const SORTS = [
  '',
  'series',
  'title',
  'status_changed',
  'last_read',
  'added',
  // Several, with their numbers.
  'series,title,added',
  'last_read,status_changed,added,series,title',
]

/** The spacing a reader may set for themselves (WCAG 1.4.12), which widens any font. */
const SPACED = '*, *::before, *::after { letter-spacing: 0.12em !important; word-spacing: 0.16em !important }'

test.describe('where dates are long', () => {
  test.use({ locale: 'pt-BR' })

  for (const [name, style] of [
    ['', ''],
    [', however wide the text is', SPACED],
  ] as const) {
  test(`no problem, status, date or header of the list is cut${name}`, async ({ page, server }) => {
    const library = await troubled(page, server)
    // 320 px is also what 400% zoom leaves of 1280.
    for (const width of [320, 390, 600, 620, 768, 900, 1280]) {
      await page.setViewportSize({ width, height: 800 })
      for (const sort of SORTS) {
        const sorted = sort && `&sort=${sort}`
        await page.goto(`${server.url}/libraries/${library}?view=list${sorted}`)
        await expect(page.getByText('Missing: its file is gone')).toBeVisible()
        await expect(page.getByText('Unreadable: it can’t be opened')).toBeVisible()
        // Through the style sheet's own object, which the content security policy allows.
        if (style) {
          await page.evaluate((rule) => {
            const sheet = document.styleSheets[0]!
            sheet.insertRule(rule, sheet.cssRules.length)
          }, style)
          // The list hears of wider text with the next frame, and draws itself again.
          await page.evaluate(
            () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))),
          )
        }
        const at = `${width} px by ${sort}`
        expect.soft(await cut(page, '.state'), `status at ${at}`).toEqual([])
        expect.soft(await cut(page, '.cell-state, .cell-fact'), `cell at ${at}`).toEqual([])
        expect.soft(await cut(page, '.virtual-head > div'), `header at ${at}`).toEqual([])
        expect.soft(await overlapping(page), `headers at ${at}`).toEqual([])
        const small = await page.locator('.virtual-head button').evaluateAll((buttons) =>
          buttons.filter((button) => button.getBoundingClientRect().height < 43.5).length,
        )
        expect.soft(small, `headers to touch at ${at}`).toBe(0)
        const spill = await page.locator('.virtual-body [role="row"]').evaluateAll((rows) =>
          rows.filter((row) => {
            const around = row.getBoundingClientRect()
            // A margin of 4 px at the top and foot, so that no row runs into the next.
            return [...row.children].some((cell) => {
              const box = cell.getBoundingClientRect()
              return box.top < around.top + 4 || box.bottom > around.bottom - 4
            })
          }).length,
        )
        expect.soft(spill, `full rows at ${at}`).toBe(0)
        // A header's button, and so the outline drawn inside it, is wholly in its column.
        const clipped = await page.locator('.virtual-head button').evaluateAll((buttons) =>
          buttons.filter((button) => {
            const cell = button.parentElement!
            const box = button.getBoundingClientRect()
            const style = getComputedStyle(cell)
            const around = cell.getBoundingClientRect()
            return style.overflow !== 'visible' && (box.left < around.left || box.right > around.right)
          }).map((button) => button.textContent),
        )
        expect.soft(clipped, `header buttons at ${at}`).toEqual([])
        expect
          .soft(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth))
          .toBeLessThanOrEqual(0)
      }
    }
  })
  }
})

/** What is under the pointer in the middle of an element: the link it is part of, and the text
 * shown on hover, which is that of the nearest element that has one. */
const under = (page: Page, selector: string) =>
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

const LONG = 'A very long invented name '.repeat(5).trim()

test('a long name keeps its numbers, and can be read under the pointer', async ({
  page,
  server,
}) => {
  await server.start('titled')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')

  for (const width of [1280, 1024, 390]) {
    await page.setViewportSize({ width, height: 720 })
    await page.goto(`${server.url}/libraries/${library}?view=list`)
    const grid = page.getByRole('grid')
    await expect(grid.getByRole('link')).toHaveCount(6)
    await expect(grid.getByRole('link', { name: `${LONG} Vol. 2 #7`, exact: true })).toBeVisible()
    // Every number is wholly in its cell, and the long names are what is cut.
    const numbers = await page.locator('.name-keep').evaluateAll((parts) =>
      parts.map((part) => {
        const box = part.getBoundingClientRect()
        const cell = part.closest('[role="gridcell"]')!.getBoundingClientRect()
        return part.scrollWidth <= part.clientWidth + 1 && box.right <= cell.right + 1
      }),
    )
    expect(numbers.length, `${width} px`).toBeGreaterThan(2)
    expect(numbers, `${width} px`).not.toContain(false)
    expect((await cut(page, '.name-cut')).length, `${width} px`).toBeGreaterThan(0)

    const row = (name: string) => `.virtual-body [role="row"]:has(a[title^="${name}"])`
    const titled = `${row('The Lantern Road')}`
    for (const part of ['.line-title', '.cell-series', '.line-detail']) {
      if ((await page.locator(`${titled} ${part}`).count()) === 0) continue
      const found = await under(page, `${titled} ${part}`)
      expect(found.link, `${part} at ${width} px`).toMatch(/^\/comics\/\d+$/)
      expect(found.hover, `${part} at ${width} px`).toContain(
        part === '.line-title' ? 'The Lantern Road' : 'Paper Harbour',
      )
    }
  }

  // A press on the series is a press on the comic.
  await page.setViewportSize({ width: 1280, height: 720 })
  // Afresh, so that nothing is left scrolled or still being laid out.
  await page.goto(`${server.url}/libraries/${library}?view=list&sort=title`)
  await expect(page.getByRole('grid').getByRole('link')).toHaveCount(6)
  const series = (await page.locator('.cell-series').first().boundingBox())!
  await page.mouse.click(series.x + series.width / 2, series.y + series.height / 2)
  await expect(page).toHaveURL(/\/comics\/\d+$/)
})

test('the solid triangle is large, and in the middle of its box', async ({ page, server }) => {
  await server.start('titled')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')

  for (const order of ['asc', 'desc']) {
    await page.goto(`${server.url}/libraries/${library}?view=list&sort=title&order=${order}`)
    const triangle = (await page.locator('.sort-mark .solid').boundingBox())!
    const box = (await page.locator('.sort-mark:has(.solid)').boundingBox())!
    expect(triangle.width).toBeGreaterThanOrEqual(8.5)
    expect(triangle.width).toBeLessThanOrEqual(11)
    expect(triangle.height).toBeGreaterThanOrEqual(6)
    expect(triangle.height).toBeLessThanOrEqual(8)
    for (const [at, size] of [
      ['x', 'width'],
      ['y', 'height'],
    ] as const) {
      expect(Math.abs(triangle[at] + triangle[size] / 2 - (box[at] + box[size] / 2))).toBeLessThan(1)
    }
  }
})

/** The box under this caption. Its label holds its choices too, which a search by label reads. */
const box = (page: Page, caption: string) =>
  page.locator(`label:has(> span:text-is("${caption}")) select`)
const boxes = (page: Page) =>
  Promise.all(['Sort by', 'Order'].map((caption) => box(page, caption).count()))

test('the sort boxes are there only while a column to sort by has no header', async ({
  page,
  server,
}) => {
  await server.start('titled')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  // Counts the most boxes there have been at once, from before the page draws any.
  await page.addInitScript(() => {
    new MutationObserver(() => {
      const now = document.querySelectorAll('.controls select').length
      const most = Number(sessionStorage.getItem('most-boxes') ?? 0)
      if (now > most) sessionStorage.setItem('most-boxes', String(now))
    }).observe(document, { childList: true, subtree: true })
  })
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const links = page.getByRole('grid').getByRole('link')
  await expect(links).toHaveCount(6)

  // With room for every header, they are never drawn, not even while the page loads.
  expect(await boxes(page)).toEqual([0, 0])
  expect(await page.evaluate(() => sessionStorage.getItem('most-boxes'))).toBe('2')

  /** Whether they are there at this width, having checked that it goes with the headers. */
  const at = async (width: number) => {
    await page.setViewportSize({ width, height: 720 })
    // The page hears of its new width with the next frame.
    await page.evaluate(
      () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))),
    )
    let there = false
    // The toolbar and the list each hear of it, so wait for them to agree.
    await expect
      .poll(
        async () => {
          const [sort, order] = await boxes(page)
          const headers = await page.getByRole('columnheader').allTextContents()
          const every = ['Title', 'Series', 'Status changed', 'Last read', 'Date added'].every(
            (name) => headers.some((header) => header.startsWith(name)),
          )
          there = sort === 1
          return order === sort && (sort === 0) === every
        },
        { message: `${width} px`, timeout: 5000 },
      )
      .toBe(true)
    return there
  }
  // The narrowest window without them.
  let without = 1280
  while (!(await at(without - 1))) without--
  expect(without).toBeGreaterThan(560)

  const tops = () =>
    page.evaluate(() => [
      document.querySelector('.virtual')!.getBoundingClientRect().top,
      document.documentElement.scrollWidth - innerWidth,
    ])
  await at(without)
  const wide = await tops()
  await at(without - 1)
  // Nothing under the toolbar moves as they come and go.
  expect(await tops()).toEqual(wide)

  // One that had the focus hands it on as it goes.
  await box(page, 'Sort by').focus()
  await at(without)
  await expect(box(page, 'View')).toBeFocused()
  // Gone from the keyboard's way too: from the view box straight to the filter.
  await page.keyboard.press('Tab')
  await expect(box(page, 'Show')).toBeFocused()

  // Covers have no headers, and so always the boxes.
  await box(page, 'View').selectOption('covers')
  expect(await boxes(page)).toEqual([1, 1])
})

/** Each name with its numbers: how much of the name shows, of how much, and whether the
 * numbers are cut, which they may be only once the name is down to its least. */
const named = (page: Page) =>
  page.locator('.name').evaluateAll((names) =>
    names.map((name) => {
      const [first, keep] = name.children as unknown as [HTMLElement, HTMLElement]
      const em = parseFloat(getComputedStyle(first).fontSize)
      const range = document.createRange()
      range.selectNodeContents(first)
      return {
        text: name.textContent,
        shows: first.getBoundingClientRect().width,
        of: range.getBoundingClientRect().width,
        least: 4 * em,
        cut: keep.scrollWidth > keep.clientWidth + 1,
        ellipsis: getComputedStyle(keep).textOverflow,
      }
    }),
  )

test('a long volume and number leaves the start of the name to be seen', async ({
  page,
  server,
}) => {
  await server.start('numbers')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')

  let cuts = 0
  for (const [width, style] of [
    [1280, ''],
    [1024, ''],
    [768, ''],
    [390, ''],
    [1024, SPACED],
    [768, SPACED],
    [320, SPACED],
  ] as const) {
    await page.setViewportSize({ width, height: 1400 })
    await page.goto(`${server.url}/libraries/${library}?view=list`)
    await expect(page.getByRole('grid').getByRole('link')).toHaveCount(5)
    if (style) {
      await page.evaluate((rule) => {
        const sheet = document.styleSheets[0]!
        sheet.insertRule(rule, sheet.cssRules.length)
      }, style)
      await page.evaluate(
        () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))),
      )
    }
    for (const name of await named(page)) {
      const at = `${name.text} at ${width} px${style && ', spaced'}`
      // The start of the name: all of a short one, and four ems or so of a long one.
      expect.soft(name.shows, at).toBeGreaterThanOrEqual(Math.min(name.of, name.least) * 0.85 - 1)
      if (name.cut) {
        cuts += 1
        expect.soft(name.ellipsis, at).toBe('ellipsis')
        expect.soft(name.shows, `${at}: numbers cut too soon`).toBeLessThanOrEqual(name.least + 2)
      }
    }
  }
  // Some had to be, or the rest has shown nothing.
  expect(cuts).toBeGreaterThan(0)

  // Given just the room that both take, nothing is cut: a name of narrow letters too.
  await page.setViewportSize({ width: 1280, height: 1400 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  await expect(page.getByRole('grid').getByRole('link')).toHaveCount(5)
  const short = await page.locator('.name').evaluateAll((names) =>
    names.flatMap((name) => {
      const parts = [name.querySelector('.name-cut')!, name.querySelector('.name-keep')!]
      const widths = () => parts.map((part) => part.getBoundingClientRect().width)
      const texts = parts.map((part) => {
        const range = document.createRange()
        range.selectNodeContents(part)
        return range.getBoundingClientRect().width
      })
      const gap = parseFloat(getComputedStyle(name).columnGap)
      const element = name as HTMLElement
      element.style.width = `${texts[0]! + gap + texts[1]! + 0.5}px`
      const cut = widths().some((width, n) => width < texts[n]! - 0.05)
      element.style.width = ''
      return cut ? [name.textContent] : []
    }),
  )
  expect(short).toEqual([])
})

test('while a new sort loads the list stays, and two quick presses both count', async ({
  page,
  server,
}) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 1100, height: 700 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const grid = page.getByRole('grid', { name: 'Comics' })
  const rows = page.locator('.virtual-body [role="row"]')
  await expect(rows).toHaveCount(12)
  const before = await rows.first().textContent()
  // Every answer from here waits until it is let go.
  let answer = () => {}
  const held = new Promise<void>((resolve) => (answer = resolve))
  await page.route('**/api/comics?*', async (route) => {
    await held
    await route.continue()
  })

  const added = page.getByRole('button', { name: 'Date added' })
  const header = page.getByRole('columnheader', { name: 'Date added' })
  await added.focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Enter')

  await expect(header).toHaveAttribute('aria-sort', 'descending')
  await expect(grid).toHaveAttribute('aria-busy', 'true')
  await expect(added).toBeFocused()
  expect(await rows.first().textContent()).toBe(before)

  answer()
  await expect(grid).not.toHaveAttribute('aria-busy')
  await expect(header).toHaveAttribute('aria-sort', 'descending')
  await expect(added).toBeFocused()

  // Unsorted again, its column goes in a narrower window, and the title's header has the focus.
  await page.keyboard.press('Enter')
  await expect(page).not.toHaveURL(/sort=/)
  await expect(grid).not.toHaveAttribute('aria-busy')
  await expect(added).toBeFocused()
  await page.setViewportSize({ width: 600, height: 700 })
  await expect(header).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Title' })).toBeFocused()
})

test('with text twice the size a phone list is no wider than the window', async ({
  page,
  server,
}) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 360, height: 640 })

  // A sort by a date adds a third header, which is too much for one line of these words.
  for (const sorted of ['', '&sort=title']) {
    await page.goto(`${server.url}/libraries/${library}?view=list${sorted}`)
    await expect(page.getByRole('grid').getByRole('link')).not.toHaveCount(0)
    await page.evaluate(() => (document.documentElement.style.fontSize = '200%'))
    // A new width has the list measured again.
    await page.setViewportSize({ width: 361, height: 640 })
    await page.setViewportSize({ width: 360, height: 640 })
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), {
        message: sorted,
      })
      .toBeLessThanOrEqual(0)
  }
})

test('a sort that fails leaves the focus on the way to try again, and a way to sort', async ({
  page,
  server,
}) => {
  await server.start('flat')
  await setUp(page, server)
  const library = await addLibrary(page, server, 'comics')
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto(`${server.url}/libraries/${library}?view=list`)
  const links = page.getByRole('grid', { name: 'Comics' }).getByRole('link')
  await expect(links).toHaveCount(12)
  await page.route('**/api/comics?*', (route) =>
    route.fulfill({ status: 500, json: { detail: 'No.' } }),
  )

  const added = page.getByRole('button', { name: 'Date added' })
  const again = page.getByRole('button', { name: 'Try again' })
  await added.focus()
  await page.keyboard.press('Enter')
  await expect(again).toBeFocused()
  await expect(page.locator('.controls select')).toHaveCount(4)
  // Failing still, it has the focus again.
  await page.keyboard.press('Enter')
  await expect(again).toBeFocused()

  await page.unroute('**/api/comics?*')
  await page.keyboard.press('Enter')
  await expect(added).toBeFocused()
  await expect(links).toHaveCount(12)
  await expect(page.locator('.controls select')).toHaveCount(2)
})
