# Search timed in a real browser: implementation plan

**Goal:** the `@scale` browser test also times a search, from its last key press to its results on screen, for a common word, a rare one and Japanese text, against the 500 ms of the design (section 12).

**Issue:** 87. **Branch:** `feature/search-timing-test`, to `develop`. **Pull request title:** `test(e2e): time a search from its last key to its results` (`test:` stays out of the changelog).

## What is there today

- `tests/e2e/scale.spec.ts` times the cover grid (lines 71-87) and page turns (89-119), not search. `tests/integration/test_scale.py` times the server alone, best of three, with no browser and no pause.
- The search box waits 250 ms after the last change (`PAUSE_MS`, `web/src/components/SearchBox.tsx:10`). The design does not mention the pause. The issue says "from the last key press", so it counts, and leaves 250 ms for the server and the page.
- The generated library (`make_comics.py:84-93`, used by this test only) has a common word, "series" (19,999 comics), and a rare one, "aardvark" (1). It has no Japanese text.
- CI runs `@scale` as a step of its own on amd64, in Chromium, with no retries. In ten runs of 2026-12-27 the grid took 276 to 440 ms and a page turn 3 to 33 ms, each held to its limit by its slowest sample.

## Global constraints

- Only the test, its generated comics and documents change. No app code, API, migration or workflow.
- If search misses 500 ms, report it as a new issue with the figures. Don't fix it here, raise the limit or leave out the pause.
- Invented names only. Nothing from `data/`.
- `TODO.md` before the work, and a `SUMMARY.md` entry in each commit. No co-author or AI lines.
- Run the timings with nothing else busy on the machine.

## Review focus

- Old results timed as new ones: the number of comics and every name in the window must be those of this search, and the server must have been asked for exactly this word.
- Answers the page already has: React Query keeps them in memory, so each sample is on a page loaded anew. The API itself is `no-store`.
- Japanese that is never timed: Playwright sends no `keydown` for a character that is not on a US keyboard, only `input` (its documents, `keyboard.type`).
- A slowdown that is averaged away: the slowest sample is what counts.

## Decisions

- **On screen** means the number of comics found and the name of every comic in the window, plus one frame, as the page turn does. Covers are not waited for: `Cover` waits another 120 ms on purpose before it asks for one. (Rick, 2026-12-27.)
- **When it starts:** `timeStamp` of the event, not the time its handler ran, so that a busy page is not hidden. Of `keydown` and `input`, the first to come. "台" comes with no `keydown`, and its `input` is stamped only when the page gets to it, so for that word the time a busy page kept it waiting is not counted.
- **Samples:** three for each word, all printed, and the slowest of the nine is held to the limit, as for the grid. No separate warm-up: the pages before it have warmed the server, and a slow first search is a real one. (Rick, 2026-12-27.)
- **Japanese:** the last series, 99 comics, becomes "霧の灯台", an invented name. The total stays 20,000 and Aardvark still sorts first. The word is "灯台": with two characters it is too short for the trigram index (`search_index.py`, `_TRIGRAM = 3`), so the server reads every text, which is the slow way. `test_scale.py` covers longer words and richer records.
- "Series" then finds 19,900, "aardvark" 1 and "灯台" 99, which add up to 20,000.
- The searches go in the same test, as making and scanning the comics takes two to three minutes.

## Task 1: the test, and a Japanese series

**Files:** `TODO.md`, `tests/e2e/scale.spec.ts`, `tests/e2e/make_comics.py`, `CONTRIBUTING.md`, `SUMMARY.md`

- [x] Add the `TODO.md` entry below.
- [x] In `scale.spec.ts`, beside the other limits:

```ts
const SEARCH_MS = 500

// What to type, how many comics that finds, and what each of their names says.
const SEARCHES = [
  { word: 'series', count: '19,900 comics', name: 'Series' },
  { word: 'aardvark', count: '1 comic', name: 'Aardvark' },
  // Two characters, too few for the index: the server reads through every text.
  { word: '灯台', count: '99 comics', name: '霧の灯台' },
]
```

- [x] After `turnTime`:

```ts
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
      // A character that is not on the keyboard comes without a key.
      window.addEventListener('keydown', typed, true)
      window.addEventListener('input', typed, true)
    },
    { count, name },
  )
  await page.keyboard.type(word.slice(-1))
  const found = await page.waitForFunction(() => (window as { found?: number }).found)
  // The results of the word without its last letter can look the same.
  expect(asked, `searched for while typing ${word}`).toEqual([word])
  return (await found.jsonValue())!
}
```

- [x] Between the grid and the reader:

```ts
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
```

- [x] With the other limits at the end, between the grid's and the turns'. The test's name gains "search within 500 ms".

```ts
  expect(
    Math.max(...searches),
    `search within ${SEARCH_MS} ms: ${searches.join(', ')}`,
  ).toBeLessThan(SEARCH_MS)
```

- [x] Run it before changing `make_comics.py`, with the count for "series" set to `19,999 comics` for this run only. Expected: "series" and "aardvark" are timed, then "灯台" fails, as `waitForFunction` waits 30 s for comics that are not there. Put `19,900` back.
- [x] In `make_comics.py`, in the loop of `scale`, and say in the comment above it that the last series has a Japanese name to search for:

```python
        name = "霧の灯台" if series == SCALE_SERIES - 1 else f"Series {series:03}"
        comic(f"{name}/{name} {issue + 1:03}.cbz", pages=1, first=number)
```

- [x] Run it. Expected: PASS, with three lines that begin "search for", and the grid and the page turns about as before.
- [x] `CONTRIBUTING.md:101`: "The timing test makes 20,000 comics, times the cover grid, searches and page turns, and runs in Chromium only."
- [x] Do task 2, then the checks, the `SUMMARY.md` entry and one commit: `test(e2e): time a search from its last key to its results`.

## Task 2: see it fail for the right reasons

Each is a temporary edit of `scale.spec.ts`, run and then taken out. For quicker runs, leave out the grid's loop and the reader meanwhile.

- [x] **A slower search.** Before `fresh.goto`, add the lines below. Expected: every sample about 300 ms longer, and "search within 500 ms" fails with all nine.

```ts
      await fresh.route(
        (url) => url.pathname === '/api/comics' && url.searchParams.has('q'),
        async (route) => {
          await new Promise((resolve) => setTimeout(resolve, 300))
          await route.continue()
        },
      )
```

- [x] **Slow only once.** The same, for one of the nine samples. Expected: it still fails.
- [x] **Results of an earlier word.** `await page.waitForTimeout(400)` before the last key. Expected: fails with "searched for while typing series", received `["serie"]`. "serie" finds the same comics, so their results end the wait one frame after the last key, before "series" has been asked for. It is the check of what was asked that catches it.
- [x] **Wrong results.** The name for "series" as `Nowhere`. Expected: times out, with no figure for it.
- [x] `git diff` shows none of these.

## Checks

```bash
uv run ruff check && uv run ruff format --check
pnpm --dir web lint
pnpm --dir web typecheck
pnpm --dir web e2e --grep @scale        # needs Docker; note the figures
```

- [ ] In the pull request, read "Timings with 20,000 comics" in the log of `container (amd64)`, and put its figures in the description. Nothing in `ci.yml` changes.
- [ ] If the slowest sample there is over 400 ms, say so to Rick before merging: a limit that close would fail now and then. If it is over 500 ms, see the global constraints.

`CLAUDE.md` and `AGENTS.md` stay as they are: no rule or command changes.

## `TODO.md` entry

```md
## [YYYY-MM-DD] Feature: Search timed in a real browser

**Objective:**
Know that search meets the design's 500 ms with 20,000 comics where people see it, not only on the server (issue 87).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-search-timing.md`. The `@scale` test also times a common word, a rare one and Japanese text, from the last key press, the box's pause of 250 ms included.

**Tests:**
`tests/e2e/scale.spec.ts`, seen to fail with a slower search, an earlier word's results, wrong results and no Japanese comics.

**Risks & Tradeoffs:**
Half of the 500 ms is the pause. Covers are not timed. The comics have little metadata, and composing Japanese is tested only in `SearchBox.test.tsx`.
```

## `SUMMARY.md` entry

```md
## [YYYY-MM-DD HH:MM] Commit Summary

**Change Type:** Feature
**Scope:** browser tests

**Summary:**
The timing test with 20,000 comics also times searches for a common word, a rare one and Japanese text. The last of its generated series has a Japanese name. Measured: <the figures>.

**Rationale:**
It times from the last key press to the names on screen, so the box's pause counts, as it does for a person. The slowest sample must meet the limit, as for the grid: a median would hide a search that is slow now and then.

**References:**
- TODO.md: Search timed in a real browser
- Issue: GH-87
```

## Decided by Rick, 2026-12-27

1. **"On screen" means the number found and the names, not covers.** It is what says whether the search worked. A slow cover is not noticed here. Waiting for covers too would put the pause (250 ms) and the wait before a cover is asked for (120 ms) into the 500 ms, and fail for reasons that are not search.
2. **The slowest of three samples for each word is held to 500 ms.** As for the grid and page turns. One hiccup of the machine fails the run; a median of five would also forgive a search that is slow twice in five.

## "Done when", checked

| The issue asks for | Where |
|---|---|
| the browser test also times search | `scale.spec.ts`, in the `@scale` step that CI already runs |
| from the last key press | the event's own time, pause included |
| to results on screen | number and names, all from this search, plus one frame |
| a common word, a rare one, Japanese text | "series", "aardvark", "灯台" |

## Tried beforehand

The helper was run on one Mac in headless Chromium, outside the repository, with 20,000 records of these names written to the database and no container. Three samples for each word: 278 to 305 ms. With 300 ms added to each answer: 580 to 599 ms. A pause before the last key and a wrong name failed as task 2 says. Since then `asked` was changed to leave out requests with no `q`. Not tried: the container, a real scan, or CI's machine.
