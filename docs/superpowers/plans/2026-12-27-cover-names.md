# Volume and number under covers: implementation plan

**Goal:** under a cover, a long series name is cut and the volume and number are not, in the title and in the line under it (issue 76).

**Cause:** `CoverGrid.tsx` draws each name as one text. `.cell-title` cuts it after two lines and `.cell-detail` after one (`web/src/styles.css:593-606`), and the volume and number are at its end. `names()` already gives them apart, and `itemOf` in `routes/library.tsx` already passes them on; `CoverGrid` does not use them.

**Approach:** the list's `Name` component, shared.

- **Title that is a place in a series:** the name keeps up to two lines, as now. The numbers follow it on its line if both fit, or else take the next line. Such a comic has no line under its title, so there is room.
- **Line under a title:** one line, cut as in the list. The name gives way first, down to 3em (4em in the list).

No cell gets taller. No API change, no migration, no new dependency.

**Execution:** one session on `bugfix/cover-issue-number`, then one reviewer.

## Decision: cells keep their height

Rick chose option A on 2026-12-27. A year as the volume with a long number, such as "Vol. 2019 #1234", in the line under a comic's own title, on a phone:

| | For | Against |
|---|---|---|
| **A. Same height, 3em least (chosen)** | No more scrolling. In the trial below, whole at every width in the Mac's font. | In a wide font such as DejaVu Sans, four digits beside a year are cut in cells under about 165 px, and three under about 155 px. |
| B. One more line for every cell | The numbers can always go on their own line. | Every row is about 19 px taller, most of them for nothing. |

## What a trial showed

A static page with the real stylesheet, in Chromium, Firefox and WebKit on a Mac, in the system font and in Verdana (standing in for DejaVu Sans, which is not on this Mac), with cells of 150, 158 and 173 px:

- All three engines laid it out alike. The tallest caption was 4.97rem, as today; a cell has 4.75rem and the 12 px gap.
- With the list's 4em, "Vol. 2019 #1234" was cut at 158 px in the Mac's own font. With 3em it was whole at 150 px.
- The component change alone, in a scratch copy, passed all 570 web tests.

Not tried: DejaVu Sans itself, Linux, and the real app in a browser.

## Global constraints

- Tests first. An entry in `SUMMARY.md` before each commit. No AI or co-author lines.
- Only invented names, in tests, pictures and documents.
- The status under a cover ("Page 12 of 24") stays, and so do both lines of a problem.
- The list looks and behaves as before.
- `CLAUDE.md` and `AGENTS.md` change together.

## Review focus

- **Height:** rows are placed by number and never measured, so a caption with a line too many runs into the next cover. The worst case is a file problem (two lines) under a long place.
- **A screen reader** hears the name, a space, then the numbers, once.
- **A title of its own** that happens to end like the numbers is not split.
- **Series groups** have no numbers and must look as before.
- **Fonts:** no browser test may depend on the pixel width of one font.

## Task 1: covers draw the numbers apart

**Files:** new `web/src/components/Name.tsx`; `web/src/components/ComicList.tsx`, `CoverGrid.tsx`, `CoverGrid.test.tsx`

**Decisions**

- Move `Name` out of `ComicList.tsx` unchanged. `numbering` moves from `ListItem` to `CoverItem`, which `ListItem` extends.
- The title gets the numbers only when there is no `detail`, as in the list: `numbering={item.detail ? undefined : item.numbering}`.
- The detail gets a `title`, so that hovering shows all of it. The title has one already.

- [x] Tests first, in `CoverGrid.test.tsx`:
  - `the volume and number stay apart from the name, in the title or under it`, with two items. `{title: 'Saga Vol. 2 #8', numbering: 'Vol. 2 #8'}`: in `.cell-title`, `.name-cut` is "Saga" and `.name-keep` is "Vol. 2 #8". `{title: 'The Siege', detail: 'Saga Vol. 2 #7', numbering: 'Vol. 2 #7'}`: `.cell-title` has no `.name`, and `.cell-detail` has "Saga" and "Vol. 2 #7". No axe violations.
  - `a cut name is whole on hover and to a screen reader`: `.cell-title` and `.cell-detail` each have their whole text as `title`; the links are named exactly "Saga Vol. 2 #8" and "The Siege Saga Vol. 2 #7".
  - `a title of its own that ends like its number is left whole`: `{title: 'Annual #7', detail: 'Saga #7', numbering: '#7'}`: `.cell-title` has no `.name`.
- [x] `pnpm --dir web test --run src/components/CoverGrid.test.tsx`: see them fail.
- [x] Make the change. See them pass, and `src/list.test.tsx` with no edits.
- [x] Commit with task 2: until the styles are there, a long name has one line only.

## Task 2: the name gives way, not the numbers

**Files:** `web/src/styles.css`, `web/src/components/CoverGrid.test.tsx`

**Decisions**

- `flex-wrap` does the work. The name's basis is its whole width on one line, at most the cell's, so the numbers move down exactly when both don't fit. Nothing is measured by script.
- The two-line cut moves from `.cell-title` to the name in it. A title with no `.name` keeps today's rule.
- Beside a problem the name has one line: name, numbers, and two lines of problem are the four there are.
- Left-aligned as today, also for a name in a right-to-left script.

After the `.name` rules, which the list keeps:

```css
.cell-title:has(> .name) {
  display: block;
}

.cell-title > .name {
  flex-wrap: wrap;
}

.cell-title .name-start {
  flex: 0 1 auto;
  width: auto;
  max-width: 100%;
}

.cell-title .name-cut {
  display: -webkit-box;
  white-space: normal;
  overflow-wrap: anywhere;
  text-align: left;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}

.cell-title:has(~ .problem) .name-cut {
  -webkit-line-clamp: 1;
  line-clamp: 1;
}

.cell-detail .name-start {
  width: 3em;
}
```

- [x] Test first, beside the one that reads the stylesheet for `.cell-status.problem`: `beside a problem a long name has one line, so that the problem keeps two`. The rule for `.cell-title:has(~ .problem) .name-cut` has `line-clamp: 1`. See it fail.
- [x] Add the styles, each with a comment that says why. See it pass.
- [x] `pnpm --dir web test --run`, `lint`, `typecheck`, `build`. Commit.

## Task 3: browser test in all three engines

**Status:** run on a Mac on 2026-12-27: the whole suite without `@scale`, 81 of 81 in three engines, and after two checks were tightened, `covers.spec.ts` and `list.spec.ts`, 45 of 45. The browser tests have not run on Linux (DejaVu Sans): CI's browser job must be green before the merge.

**Files:** new `tests/e2e/covers.spec.ts`; new `web/e2e/measure.ts`; `tests/e2e/list.spec.ts`

**Decisions**

- `cut` and `under` move from `list.spec.ts` to `measure.ts`, for both files to use.
- The `titled` and `numbers` sets of `make_comics.py` have what is needed, so no new comics.
- Widths 1280, 1024, 390 and 360. How many columns there are, and any width in px, is not asserted: scroll bars and fonts differ.

- [x] `under a cover a long name keeps its volume and number`, set `titled`, comics 002 and 006 saved at page 1 (which shows as "Page 2 of 4"). At each width:
  - Six links, one named exactly `${LONG} Vol. 2 #7 Page 2 of 4`.
  - Each `.name-keep` is within its cell, and `cut(page, '.name-keep')` is empty. `cut(page, '.name-cut')` is not empty.
  - "Page 2 of 4" is seen twice. In every cell the last line ends above the next row's top.
  - `under` the middle of 006's `.cell-title` gives `${LONG} Vol. 2 #7`, and of 002's `.cell-detail` `${LONG} Vol. 2 #1234`. Both are in a link to `/comics/<id>`.
- [x] Same test, then: delete comic 006's file, scan, wait for one missing comic, reload at 360. "Missing: its file is gone" and "Vol. 2 #7" are both whole, and end above the next row's top or the grid's end.
- [x] `under a cover a very long number leaves the start of the name`, set `numbers`, at each width: every name shows all of itself or at least 3em (with the 0.85 allowance for the font that the list's test has). In `.cell-detail`, numbers are cut only where the name is down to 3em. In `.cell-title`, they are cut only on a line of their own. At least one is cut, with an ellipsis.
- [x] Check that the tests can fail: with task 2's styles taken out, the first one does.
- [x] `pnpm --dir web e2e covers list badges scroll-place accessibility` on the Mac. For DejaVu Sans on Linux, CI's browser job, which must be green before the merge.
- [x] Look at the page at 360 and 1280, light and dark. The pictures in `docs/screenshots/` have short names; retake one only if it has changed. Commit.

## Task 4: documents

**Files:** `TODO.md`, `SUMMARY.md`, `CLAUDE.md`, `AGENTS.md`

- [x] `CLAUDE.md` and `AGENTS.md`, under "Web app": "Draw a comic's name through `Name` (`components/Name.tsx`), which cuts the series and not the volume and number after it. Under a cover there is room for four lines (`CAPTION_REM`), and the rows are not measured: a new line there must take the place of another." Then `uv run pytest tests/unit/test_agents_file.py`.
- [x] `TODO.md`, written before task 1:

```md
## [2026-12-27] Fix: The volume and number under a cover

**Objective:**
Issues of a series with a long name can be told apart in the covers view (issue 76).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-cover-names.md`: the list's `Name`, shared. In a title the numbers take their own line when they don't fit; in the line under it the name gives way.

**Tests:**
Unit tests for the parts, the hover text and the spoken name. Browser tests in three engines, at phone and desktop widths, with very long names and numbers, a status and a missing file.

**Risks & Tradeoffs:**
Cells keep their height, so under a title of its own a year and a four-digit number can still be cut in a narrow cell with a wide font.
```

- [x] `SUMMARY.md`, at the top before each commit; for tasks 1 and 2:

```md
## [2026-12-27 HH:MM] Commit Summary

**Change Type:** Fix
**Scope:** covers view

**Summary:**
Under a cover, a long series name is cut and the volume and number stay. In a title they take a line of their own when they don't fit beside the name. Hovering over the line under a title shows all of it.

**Rationale:**
The list's `Name` is shared, so both views follow one rule. The list's single line was not used for titles, as it would show less of the name than before. A taller cell was not needed: a comic named by its series has no second line.

**Bug Fix Context (if applicable):**
The name was one text cut at its end, which is where the volume and number are.

**References:**
- TODO.md: The volume and number under a cover
- Issue 76
```

## Task 5: pull request, once Rick says so

- [ ] To `develop`: `fix(web): keep the volume and number in view under covers with a long series name`. It has pictures at 360 and 1280 px, and says "Closes #76", which GitHub acts on once the change is on `main`, the default branch.

## Done when, checked against the issue

| Issue 76 | Task |
|---|---|
| Volume and number stay, phone and desktop, title and line under it | 1, 2; seen in 3 (the exception is the decision above) |
| A very long number leaves the start of the name | 2; second test of 3 |
| Whole name on hover and to a screen reader | 1; seen in 3 |
| Browser test in three engines | 3 |

## For issue 83, which comes next

- Cells are at least 150 px wide whatever the text size, so at 200% the line under a title has room for the 3em of name and little of the numbers. Titles do better, as their numbers have their own line. `NARROWEST` in `CoverGrid.tsx` is in px and `CAPTION_REM` in rem.
- `web/e2e/measure.ts` will have `cut` and `under` to reuse.
