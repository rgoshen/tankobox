# Spike: 20,000-cover grid

## Result

**Pass.** With 20,000 covers, the first screen was decoded and painted in under 0.6 s in every counted run, against a target of 2 s. That is on a fast Mac with the server on the same machine, so it shows the grid itself is not the problem. It does not prove the target for a home server over Wi-Fi.

| Decision | Use |
|---|---|
| Row overscan | **4 rows** |
| Thumbnail | **300x450 WebP, quality 80** |

## Setup

A production build (React 19.3.1, `@tanstack/react-virtual` 3.15.4, Vite 8.4.5) virtualizing rows, served from `127.0.0.1`, with 20,000 different generated covers. Each run started with a cold browser cache. The grid was 1200x700, giving 7 columns of 161 px and 21 covers on screen, at 2x pixel density.

Machine: MacBook with M5 Max, macOS 27.3. Safari 27.3 (60 frames per second), Chrome 159 (120 frames per second). The machine was on battery for part of the testing.

Two scroll tests ran for 10 s each, driven by the page:

- **Flick:** 8,000 px/s.
- **Sweep:** the whole list, about 82,000 px/s, like dragging the scrollbar.

A "blank" frame is one with at least one cover on screen not yet drawn. "Dropped" frames are estimated from the gaps between `requestAnimationFrame` calls, so they show main-thread stalls, not what the screen actually displayed.

## Results

Median, with the range where there were several runs. All at 300x450.

| Browser, overscan | Runs | First screen (ms) | Flick: dropped / worst / blank | Sweep: dropped / worst |
|---|---|---|---|---|
| Safari, 4 | 3 | 268 (194-275) | 0.2% / 35 ms / 0% | 7.8% / 78 ms (up to 245) |
| Safari, 2 | 1 | 280 | 0.2% / 26 ms / 0% | 8.3% / 264 ms |
| Safari, 8 | 1 | 261 | 0.2% / 30 ms / 0% | 2.6% / 115 ms |
| Chrome, 4 | 5 | 152 (114-248) | 1.0% (0-1.2) / 100 ms (10-100) / 0% | 22% (21-23) / 42 ms (42-43) |
| Chrome, 2 | 1 | 126 | 1.2% / 100 ms / 0.4% | 7% / 26 ms |
| Chrome, 8 | 1 | 128 | 0.1% / 13 ms / 0% | 27% / 58 ms |
| Chrome via Playwright, 2 | 3 | 235 (157-238) | 0.7% / 76 ms / 0.3% | 11% / 33 ms |
| Chrome via Playwright, 4 | 3 | 78 (76-78) | 0.1% / 16 ms / 0% | 6% / 33 ms |
| Chrome via Playwright, 8 | 3 | 82 (72-84) | 0.1% / 16 ms / 0% | 10% / 26 ms |

"Safari" and "Chrome" are ordinary browser windows. The five "Chrome, 4" runs come from two windows (2 runs and 3), and three of them had a single stall of about 100 ms during the flick. "Chrome via Playwright" is the same Chrome started by a script, with its own empty profile.

- **Flick scrolling is smooth** at every overscan. Overscan 2 showed a few blank frames in Chrome.
- **A sweep shows blank covers whatever the overscan.** It passes about 2,000 covers a second, more than were loaded in time. Show a plain placeholder.
- **Dropped frames in a sweep do not rank the overscan values.** The order changed between browsers and between Chrome windows. 4 is chosen because it never blanked in a flick without added delay, and 8 showed no consistent gain.

### A slower server

Each cover was delayed by 50 ms. The first screen took 574 ms (Safari), 322 ms (Chrome) and 0.28-0.45 s (Playwright). During a flick, 94-99% of frames had blank covers at overscan 2, 4 and 8, and about 93-98% of the covers on screen were blank. A browser opens only 6 connections to a plain HTTP server, about 120 covers a second here, and the flick needed about 200.

### A slower processor

Chrome via Playwright with the processor slowed, 3 runs each, overscan 4:

| Slowdown | First screen | Flick dropped / worst | Sweep dropped / worst |
|---|---|---|---|
| 4x | 143 ms | 0.7% / 50 ms | 55% / 234 ms |
| 6x | 227 ms | 1.6% / 84 ms | 83% / 350 ms |

## Thumbnail size

In this test a cell was 161 px wide, or 322 device pixels at 2x. The grid formula in the spike (150 px minimum, 12 px gap) gives wider cells on narrow screens: from 150 up to 230 px with two or more columns. A 300 px thumbnail is then enlarged:

| Grid width | Cell | Enlarged at 2x | at 3x |
|---|---|---|---|
| 375 px | 181 px | 1.21x | 1.81x |
| 430 px | 209 px | 1.39x | 2.09x |
| 768 px | 183 px | 1.22x | 1.83x |
| 950 px | 180 px | 1.20x | 1.80x |
| 1200 px | 161 px | 1.07x | 1.61x |

| Size | Median file | 20,000 covers | Looks at 2x | Sweep dropped (Playwright) |
|---|---|---|---|---|
| 200x300 | 19 KB | 382 MB | Small text visibly soft | 0.2% |
| **300x450** | **40 KB** | **809 MB** | Sharp | 6% |
| 400x600 | 74 KB | 1.5 GB | Sharp | 56% |

Sizes are file totals. **Choosing 300x450 is a judgement, based mainly on file size and decode cost**, not on a solid picture-quality measurement:

- The generated source covers are themselves 400x600. The 400 size was never scaled down, so its higher score (PSNR about 35 against 26 dB) is largely built in.
- "Looks at 2x" comes from viewing one crop of one generated cover, at 318 device pixels wide. The score did not separate 200 from 300.
- Sharpness was not tried on a phone or tablet.

**Needs a decision before Task 15:**

1. **Keep 300x450 and let cells grow (recommended).** Narrow screens use their whole width; covers there are somewhat softer.
2. **Cap the cell width in Task 15** (about 150-175 px). Less enlargement, but unused space or smaller covers on narrow screens, and 3x phones would still enlarge.

## For Task 12 (covers)

- Make 300x450 WebP at quality 80. Allow about 1 GB of thumbnails for 20,000 comics.
- Covers were sent with long-lived `immutable` caching and a versioned URL. Whether that saved repeat requests was not checked.
- Cover requests are limited by round trips on a slow link, so serve ready thumbnails with as little work per request as possible.

## For Task 15 (grid)

- Virtualize **rows**, with `overscan: 4`. Work out the column count and row height from the measured width, place each row at `index * rowHeight`, and call `virtualizer.measure()` when the row height changes.
- **Position after resizing needs code.** Remember the first item on screen, updated only by the user's scrolling. When the column count changes, set `scrollTop` to that item's row. Without this, the item was lost at every new width.
- **Keyboard focus needs code.** Use one tab stop that moves with the arrow keys. Add the focused row to the rendered rows with `rangeExtractor`, or focus is lost when it scrolls away. A column change moves cells to other rows and remounts them, so focus the cell again in a layout effect.
- With both in place, position and focus passed in Safari and Chrome. Widths were changed by setting the grid's CSS width. In headless Chrome, real key presses and viewport resizing also kept focus on the right cover; position was not checked there.
- **Height limits are far off.** The grid was 817,000 px tall at 7 columns and would be about 3 million px at 2 columns. The largest element was 33.5 million px in Safari and 16.7 million in Chrome at 2x.

## Limits of this test

- Scrolling was set by script. Real trackpad momentum and scrollbar dragging can behave differently.
- There was no API or database behind the page, and the server's files were probably already in memory.
- The delay test slows covers only, not the page or its data.
- Covers were generated, so real file sizes will vary. Generated sizes ran from 22 to 52 KB at 300x450.
- Firefox, iPad, iPhone and a real network were not tested.
- Some overscan rows are a single run.
- Ordinary Chrome dropped more sweep frames than the scripted one. The reason was not investigated.
- Two first Safari runs were discarded because the window was covered. One ordinary Chrome tab stopped drawing after two good runs, for an unknown reason; the rest ran in a new tab.

The test code is on the unmerged branch `spike/cover-grid`, in `spikes/cover-grid/`.
