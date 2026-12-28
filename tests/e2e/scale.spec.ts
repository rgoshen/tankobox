import { addLibrary, expect, type Page, setUp, signIn, test, where } from '../../web/e2e/fixtures.ts'

// The targets of the design spec, section 12.
const GRID_MS = 2000
const TURN_MS = 200
const SEARCH_MS = 500
const COMICS = 20_000

// What to type, how many comics that finds, and what each of their names says.
const SEARCHES = [
  { word: 'series', count: '19,900 comics', name: 'Series' },
  { word: 'aardvark', count: '1 comic', name: 'Aardvark' },
  // Two characters, too few for the index: the server reads through every text.
  { word: '灯台', count: '99 comics', name: '霧の灯台' },
]

const since = (began: number) => ((Date.now() - began) / 1000).toFixed(0)

/** Times, from the start of a navigation, when every cover in the window has been drawn. */
function watchForTheGrid(): void {
  const look = () => {
    const cells = [...document.querySelectorAll('[role="gridcell"]')].filter((cell) => {
      const box = cell.getBoundingClientRect()
      return box.top < window.innerHeight && box.bottom > 0
    })
    const drawn = cells.every((cell) => {
      const image = cell.querySelector('img')
      return image && !image.classList.contains('unseen') && image.complete && image.naturalWidth
    })
    if (cells.length && drawn) {
      Object.assign(window, { grid: { ms: performance.now(), covers: cells.length } })
    } else requestAnimationFrame(look)
  }
  requestAnimationFrame(look)
}

/** Presses a key, and says how long it was until the page numbered `number` was on screen. */
async function turnTime(page: Page, key: string, number: number): Promise<number> {
  // Listening before the key is pressed, or it could be missed.
  await page.evaluate((name) => {
    delete (window as { turned?: number }).turned
    const pressed = () => {
      const began = performance.now()
      const look = () => {
        const image = document.querySelector(`img[alt="${name}"]`)
        if (!image) requestAnimationFrame(look)
        // One more frame, so that the one that holds it has been drawn.
        else requestAnimationFrame(() => Object.assign(window, { turned: performance.now() - began }))
      }
      requestAnimationFrame(look)
    }
    window.addEventListener('keydown', pressed, { once: true, capture: true })
  }, `Page ${number}`)
  await page.keyboard.press(key)
  const turned = await page.waitForFunction(
    () => (window as { turned?: number }).turned,
    undefined,
    { timeout: 30_000 },
  )
  return (await turned.jsonValue())!
}

/** Types a word in the search box, and says how long it was from its last key until its results
 * were on screen: their number, and the name of every comic in the window. Covers come later. */
async function searchTime(
  page: Page,
  { word, count, name }: (typeof SEARCHES)[number],
): Promise<number> {
  const asked: string[] = []
  page.on('request', (request) => {
    const url = new URL(request.url())
    const q = url.searchParams.get('q')
    if (url.pathname === '/api/comics' && q) asked.push(q)
  })
  await page.getByRole('searchbox', { name: 'Search' }).fill(word.slice(0, -1))
  // Listening before the last key is pressed, or it could be missed.
  await page.evaluate(
    ({ count, name }) => {
      const here = () => {
        const cells = [...document.querySelectorAll('[role="gridcell"]')].filter((cell) => {
          const box = cell.getBoundingClientRect()
          return box.top < window.innerHeight && box.bottom > 0
        })
        return (
          document.querySelector('main p.hint')?.textContent === count &&
          cells.length > 0 &&
          cells.every((cell) => cell.textContent.includes(name))
        )
      }
      const typed = (event: Event) => {
        window.removeEventListener('keydown', typed, true)
        window.removeEventListener('input', typed, true)
        const look = () => {
          if (!here()) requestAnimationFrame(look)
          // One more frame, so that the one that holds them has been drawn.
          else {
            requestAnimationFrame(() =>
              Object.assign(window, { found: performance.now() - event.timeStamp }),
            )
          }
        }
        requestAnimationFrame(look)
      }
      // A character that is not on the keyboard comes without a key, and its `input` is stamped
      // only when the page gets to it, so the time a busy page kept it waiting is not counted.
      window.addEventListener('keydown', typed, true)
      window.addEventListener('input', typed, true)
    },
    { count, name },
  )
  await page.keyboard.type(word.slice(-1))
  const found = await page
    .waitForFunction(() => (window as { found?: number }).found)
    .catch((cause: unknown) => {
      throw new Error(`searched for ${word}: never saw ${count}, each named ${name}`, { cause })
    })
  // The results of the word without its last letter can look the same.
  expect(asked, `searched for while typing ${word}`).toEqual([word])
  return (await found.jsonValue())!
}

test('20,000 comics: grid usable within 2 s, search within 500 ms, preloaded page turn within 200 ms', {
  tag: '@scale',
}, async ({ page, server, browser }) => {
  test.setTimeout(45 * 60_000)
  const report = (text: string) => {
    test.info().annotations.push({ type: 'measured', description: text })
    console.log(text)
  }

  let began = Date.now()
  await server.start('scale', { inVolume: true })
  report(`made ${COMICS} comics and started the server in ${since(began)} s`)
  await setUp(page, server)
  began = Date.now()
  const library = await addLibrary(page, server, 'comics', 30 * 60_000)
  report(`the first scan of them took ${since(began)} s`)

  // The grid, three times, each in a browser that has nothing kept.
  const grids: number[] = []
  for (let n = 0; n < 3; n++) {
    const context = await browser.newContext()
    const fresh = await context.newPage()
    await signIn(fresh, server)
    await fresh.addInitScript(watchForTheGrid)
    await fresh.goto(`${server.url}/libraries/${library}`)
    const found = await fresh.waitForFunction(
      () => (window as { grid?: { ms: number; covers: number } }).grid,
    )
    const { ms, covers } = (await found.jsonValue())!
    await expect(fresh.getByRole('main')).toContainText('20,000 comics')
    grids.push(Math.round(ms))
    report(`grid: ${covers} covers on screen ${Math.round(ms)} ms after asking for the page`)
    await context.close()
  }

  // Each search three times, on a page loaded anew, as a page keeps the answers it has had.
  const searches: number[] = []
  for (const search of SEARCHES) {
    const times: number[] = []
    for (let n = 0; n < 3; n++) {
      const context = await browser.newContext()
      const fresh = await context.newPage()
      await signIn(fresh, server)
      await fresh.addInitScript(watchForTheGrid)
      await fresh.goto(`${server.url}/libraries/${library}`)
      // Not while the covers of the whole library are still coming.
      await fresh.waitForFunction(() => (window as { grid?: object }).grid)
      times.push(Math.round(await searchTime(fresh, search)))
      await context.close()
    }
    searches.push(...times)
    report(`search for ${search.word}: ${search.count} on screen after ${times.join(', ')} ms`)
  }

  // The reader, on pages the size of scanned ones.
  const asked: number[] = []
  const fetched = new Set<number>()
  const pageIndex = (url: string) => /\/pages\/(\d+)\?/.exec(url)?.[1]
  page.on('request', (request) => {
    const index = pageIndex(request.url())
    if (index) asked.push(Number(index))
  })
  page.on('requestfinished', (request) => {
    const index = pageIndex(request.url())
    if (index) fetched.add(Number(index))
  })
  await page.goto(`${server.url}/libraries/${library}`)
  await page.getByRole('grid', { name: 'Comics' }).getByRole('link', { name: /Aardvark/ }).click()
  await page.getByRole('link', { name: 'Read', exact: true }).click()
  await expect(where(page)).toHaveText('Page 1 of 8')

  const turns: number[] = []
  for (let number = 2; number <= 8; number++) {
    await expect(page.getByRole('img', { name: `Page ${number - 1}` })).toBeVisible()
    // Preloaded: the next page's bytes are here before the key is pressed.
    await expect.poll(() => fetched.has(number - 1), { intervals: [100] }).toBe(true)
    const before = asked.length
    turns.push(Math.round(await turnTime(page, 'ArrowRight', number)))
    // However quick, a turn that waits for the page to be fetched was not preloaded.
    expect(asked.slice(before), `asked for while turning to page ${number}`).not.toContain(
      number - 1,
    )
    await expect(where(page)).toHaveText(`Page ${number} of 8`)
  }
  report(`preloaded page turns: ${turns.join(', ')} ms`)

  expect(Math.max(...grids), `grid within ${GRID_MS} ms: ${grids.join(', ')}`).toBeLessThan(GRID_MS)
  expect(
    Math.max(...searches),
    `search within ${SEARCH_MS} ms: ${searches.join(', ')}`,
  ).toBeLessThan(SEARCH_MS)
  expect(Math.max(...turns), `page turn within ${TURN_MS} ms: ${turns.join(', ')}`).toBeLessThan(
    TURN_MS,
  )
})
