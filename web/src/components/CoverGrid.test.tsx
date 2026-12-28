import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { scrollWindow, setGridTop, setGridWidth } from '../test/layout'
import { CoverGrid, type CoverItem } from './CoverGrid'

const name = (index: number) => `Comic ${index}`
const cover = (index: number) => `/api/comics/${index}/cover?v=f${index}`

const wait = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms)
  })

function item(index: number, changes: Partial<CoverItem> = {}): CoverItem {
  return { href: `/comics/${index}`, title: name(index), cover: cover(index), ...changes }
}

function show(total = 20_000, getItem: (index: number) => CoverItem | undefined = item) {
  const onOpen = vi.fn()
  const onRangeChange = vi.fn()
  const user = userEvent.setup()
  const view = render(
    <main>
      <CoverGrid
        label="Comics"
        total={total}
        getItem={getItem}
        onOpen={onOpen}
        onRangeChange={onRangeChange}
      />
    </main>,
  )
  document.title = 'Comics'
  return { user, onOpen, onRangeChange, ...view }
}

const link = (index: number) => screen.getByRole('link', { name: name(index) })
const queryLink = (index: number) => screen.queryByRole('link', { name: name(index) })
const images = () => [...document.querySelectorAll('img')]
const requested = () => images().flatMap((img) => img.getAttribute('src') ?? [])
const imageOf = (index: number) => link(index).querySelector('img')!

// At the 1000 px of the fake layout there are 6 columns.
const COLUMNS = 6

test('grid renders only visible rows for 20,000 comics', async () => {
  show()

  expect(screen.getAllByRole('link').length).toBeGreaterThan(COLUMNS)
  expect(screen.getAllByRole('link').length).toBeLessThan(200)
  const grid = screen.getByRole('grid', { name: 'Comics' })
  expect(grid).toHaveAttribute('aria-rowcount', String(Math.ceil(20_000 / COLUMNS)))
  expect(grid).toHaveAttribute('aria-colcount', String(COLUMNS))
  expect(screen.getAllByRole('row')[0]).toHaveAttribute('aria-rowindex', '1')
  await expectNoViolations()
})

test('tells which items are on screen', () => {
  const { onRangeChange } = show()

  const [first, last] = onRangeChange.mock.lastCall as [number, number]
  expect(first).toBe(0)
  expect(last).toBeGreaterThan(COLUMNS)
  expect(last).toBeLessThan(200)
})

test('arrow keys move focus and Enter opens', async () => {
  const { user, onOpen } = show(100)

  await user.tab()
  expect(link(0)).toHaveFocus()
  await user.keyboard('{ArrowRight}')
  expect(link(1)).toHaveFocus()
  await user.keyboard('{ArrowDown}')
  expect(link(1 + COLUMNS)).toHaveFocus()
  await user.keyboard('{ArrowLeft}{ArrowUp}')
  expect(link(0)).toHaveFocus()
  // Nothing is before the first.
  await user.keyboard('{ArrowLeft}{ArrowUp}')
  expect(link(0)).toHaveFocus()
  await user.keyboard('{End}')
  expect(link(COLUMNS - 1)).toHaveFocus()
  // The end of a row goes on to the next.
  await user.keyboard('{ArrowRight}')
  expect(link(COLUMNS)).toHaveFocus()
  await user.keyboard('{ArrowRight}{Home}')
  expect(link(COLUMNS)).toHaveFocus()
  await user.keyboard('{Control>}{End}{/Control}')
  expect(link(99)).toHaveFocus()
  await user.keyboard('{Meta>}{Home}{/Meta}')
  expect(link(0)).toHaveFocus()
  await user.keyboard('{PageDown}')
  const down = Number(document.activeElement?.textContent?.match(/\d+/)?.[0])
  expect(down).toBeGreaterThanOrEqual(COLUMNS * 2)
  expect(down % COLUMNS).toBe(0)
  await user.keyboard('{PageUp}{ArrowRight}{Enter}')

  expect(onOpen).toHaveBeenCalledExactlyOnceWith(1)
})

test('down from above a short last row goes to the last comic', async () => {
  const { user } = show(COLUMNS + 2)
  await user.tab()
  await user.keyboard('{End}{ArrowDown}')

  expect(link(COLUMNS + 1)).toHaveFocus()
})

test('an arrow key with nowhere to go is left to the page', () => {
  show(COLUMNS + 2)
  /** Whether the key was left for the browser to scroll with. */
  const left = (index: number, key: string) => {
    act(() => link(index).focus())
    return fireEvent.keyDown(link(index), { key })
  }

  expect(left(0, 'ArrowLeft')).toBe(true)
  expect(left(0, 'ArrowUp')).toBe(true)
  expect(left(COLUMNS - 1, 'ArrowUp')).toBe(true)
  expect(left(COLUMNS + 1, 'ArrowRight')).toBe(true)
  expect(left(COLUMNS, 'ArrowDown')).toBe(true)
  expect(left(0, 'ArrowRight')).toBe(false)
  // The other keys would take the page far from the comic that has the focus.
  expect(left(0, 'Home')).toBe(false)
  expect(left(COLUMNS + 1, 'End')).toBe(false)
  expect(left(0, 'PageUp')).toBe(false)
})

test('the grid is one tab stop', async () => {
  const { user } = show(100)

  await user.tab()
  await user.keyboard('{ArrowRight}')
  await user.tab()
  expect(document.body).toHaveFocus()
  await user.tab({ shift: true })

  expect(link(1)).toHaveFocus()
})

test('a modified click is left to the browser, so a comic can open in a new tab', () => {
  const { onOpen } = show(10)

  for (const modifier of ['ctrlKey', 'metaKey', 'shiftKey'] as const) {
    expect(fireEvent.click(link(1), { [modifier]: true })).toBe(true)
  }
  expect(onOpen).not.toHaveBeenCalled()
  expect(link(1)).toHaveAttribute('href', '/comics/1')
  expect(fireEvent.click(link(1))).toBe(false)
  expect(onOpen).toHaveBeenCalledExactlyOnceWith(1)
})

test('focus survives scrolling away and a change of column count', async () => {
  const { user } = show()
  await user.tab()
  await user.keyboard('{ArrowDown}{ArrowRight}')
  const focused = COLUMNS + 1

  await scrollWindow(200_000)
  expect(queryLink(COLUMNS * 3)).not.toBeInTheDocument()
  expect(link(focused)).toHaveFocus()

  setGridWidth(400)

  expect(screen.getByRole('grid')).toHaveAttribute('aria-colcount', '2')
  expect(link(focused)).toHaveFocus()
})

const firstOnScreen = () => {
  const grid = screen.getByRole('grid')
  const columns = Number(grid.getAttribute('aria-colcount'))
  const rowHeight = parseFloat(screen.getAllByRole('row')[0]!.style.height)
  return { row: window.scrollY / rowHeight, columns, rowHeight }
}

test('changing the column count keeps the first visible comic on screen', async () => {
  show()
  await scrollWindow(50_000)
  const before = firstOnScreen()
  const anchor = Math.floor(before.row) * before.columns

  setGridWidth(400)
  await act(() => Promise.resolve())

  const narrow = firstOnScreen()
  expect(narrow.columns).toBe(2)
  expect(Math.floor(narrow.row)).toBe(Math.floor(anchor / 2))
  expect(link(anchor)).toBeInTheDocument()

  // Only the person's own scrolling moves the remembered comic.
  setGridWidth(1000)
  await act(() => Promise.resolve())
  const wide = firstOnScreen()
  expect(Math.floor(wide.row) * wide.columns).toBe(anchor)
})

test('at the top, a change of width scrolls nowhere', async () => {
  show()

  setGridWidth(400)
  await act(() => Promise.resolve())

  expect(window.scrollY).toBe(0)
})

test('covers are asked for only of cells that stay on screen', async () => {
  vi.useFakeTimers()
  show()

  // A fast scroll: every screenful is gone before it has been there long enough.
  for (let y = 10_000; y <= 300_000; y += 10_000) {
    await scrollWindow(y)
    wait(50)
    expect(requested()).toEqual([])
  }
  wait(200)

  expect(requested().length).toBeGreaterThan(0)
})

test('only a few covers load at once, those on screen first', async () => {
  vi.useFakeTimers()
  show()
  wait(200)
  const first = requested()
  expect(first).toEqual([0, 1, 2, 3].map(cover))

  // Each one that arrives lets the next begin.
  fireEvent.load(imageOf(0))
  expect(requested()).toHaveLength(5)

  // Those scrolled past give up their places.
  await scrollWindow(100_000)
  wait(200)
  // The one that had arrived is kept, in the row that is kept for the focus.
  const still = requested().filter((url) => url !== first[0])
  expect(still).toHaveLength(4)
  expect(still.filter((url) => first.includes(url))).toEqual([])
})

test('an item still being fetched can hold the focus until it arrives', async () => {
  let loaded = false
  const getItem = (index: number) => (loaded || index === 0 ? item(index) : undefined)
  const onOpen = vi.fn()
  const user = userEvent.setup()
  const grid = (
    <CoverGrid label="Comics" total={3} getItem={getItem} onOpen={onOpen} onRangeChange={() => {}} />
  )
  const view = render(grid)
  await user.tab()
  await user.keyboard('{ArrowRight}{Enter}')
  const cell = document.activeElement
  expect(cell).toHaveTextContent('Loading')
  expect(onOpen).not.toHaveBeenCalled()

  loaded = true
  view.rerender(
    <CoverGrid label="Comics" total={3} getItem={getItem} onOpen={onOpen} onRangeChange={() => {}} />,
  )

  expect(link(1)).toBe(cell)
  expect(link(1)).toHaveFocus()
})

test('a grid that starts far down the page draws what is on screen there', async () => {
  setGridTop(3000)
  show()
  const rowHeight = parseFloat(screen.getAllByRole('row')[0]!.style.height)
  const rowsOnScreen = Math.ceil(window.innerHeight / rowHeight)

  await scrollWindow(3000 + 100 * rowHeight)

  for (let row = 100; row < 100 + rowsOnScreen; row++) {
    expect(link(row * COLUMNS)).toBeInTheDocument()
  }
  expect(queryLink(94 * COLUMNS)).not.toBeInTheDocument()
})

test('a cell whose comic could not be fetched says so', () => {
  render(
    <CoverGrid
      label="Comics"
      total={2}
      getItem={() => undefined}
      failed={(index) => index === 1}
      onOpen={() => {}}
      onRangeChange={() => {}}
    />,
  )

  expect(screen.getAllByRole('gridcell').map((c) => c.textContent)).toEqual(['Loading…', 'Not loaded'])
})

/** A comic named by its place in its series, and one with a title of its own over it. */
const issues = [
  item(0, { title: 'Saga Vol. 2 #8', numbering: 'Vol. 2 #8' }),
  item(1, { title: 'The Siege', detail: 'Saga Vol. 2 #7', numbering: 'Vol. 2 #7' }),
]

const part = (index: number, selector: string) =>
  screen.getAllByRole('link')[index]!.querySelector(selector)

test('the volume and number stay apart from the name, in the title or under it', async () => {
  show(issues.length, (index) => issues[index])

  expect(part(0, '.cell-title .name-cut')).toHaveTextContent(/^Saga$/)
  expect(part(0, '.cell-title .name-keep')).toHaveTextContent(/^Vol\. 2 #8$/)
  expect(part(1, '.cell-title .name')).toBeNull()
  expect(part(1, '.cell-detail .name-cut')).toHaveTextContent(/^Saga$/)
  expect(part(1, '.cell-detail .name-keep')).toHaveTextContent(/^Vol\. 2 #7$/)
  await expectNoViolations()
})

test('a cut name is whole on hover and to a screen reader', () => {
  show(issues.length, (index) => issues[index])

  expect(part(0, '.cell-title')).toHaveAttribute('title', 'Saga Vol. 2 #8')
  expect(part(1, '.cell-title')).toHaveAttribute('title', 'The Siege')
  expect(part(1, '.cell-detail')).toHaveAttribute('title', 'Saga Vol. 2 #7')
  expect(screen.getByRole('link', { name: 'Saga Vol. 2 #8' })).toHaveAttribute('href', '/comics/0')
  expect(screen.getByRole('link', { name: 'The Siege Saga Vol. 2 #7' })).toHaveAttribute(
    'href',
    '/comics/1',
  )
})

test('a title of its own that ends like its number is left whole', () => {
  show(1, () => item(0, { title: 'Annual #7', detail: 'Saga #7', numbering: '#7' }))

  expect(part(0, '.cell-title .name')).toBeNull()
  expect(part(0, '.cell-title')).toHaveTextContent(/^Annual #7$/)
  expect(part(0, '.cell-detail .name-keep')).toHaveTextContent(/^#7$/)
})

test('a problem has the lines under the title to itself, and both of them', () => {
  show(1, () => item(0, { detail: 'Saga #1', status: 'Unreadable', problem: true }))

  expect(screen.queryByText('Saga #1')).not.toBeInTheDocument()
  expect(screen.getByText('Unreadable')).toHaveClass('problem')
  const styles = readFileSync(join(import.meta.dirname, '..', 'styles.css'), 'utf8')
  const rule = styles.match(/\n\.cell-status\.problem\s*{([^}]*)}/)?.[1]
  expect(rule).toMatch(/line-clamp:\s*2;/)
  expect(rule).toMatch(/white-space:\s*normal;/)
})

test('beside a problem a long name has one line, so that the problem keeps two', () => {
  const styles = readFileSync(join(import.meta.dirname, '..', 'styles.css'), 'utf8')
  const rule = styles.match(/\n\.cell-title:has\(~ \.problem\) \.name-cut\s*{([^}]*)}/)?.[1]
  expect(rule).toMatch(/line-clamp:\s*1;/)
})

test('a comic that will get no cover gives up on the first answer without one', () => {
  vi.useFakeTimers()
  show(1, () => item(0, { retry: false }))
  wait(200)

  fireEvent.error(document.querySelector('img')!)

  expect(document.querySelector('img')).not.toBeInTheDocument()
})

test('the keys leave room at the foot for the bar that says part did not load', async () => {
  const bottomRow = async (withBar: boolean) => {
    const grid = () => (
      <>
        <CoverGrid
          label="Comics"
          total={600}
          getItem={item}
          onOpen={vi.fn()}
          onRangeChange={vi.fn()}
        />
        {withBar && <div className="load-error" />}
      </>
    )
    const user = userEvent.setup()
    const view = render(grid())
    view.rerender(grid())
    act(() => link(0).focus())
    for (let n = 0; n < 5; n++) await user.keyboard('{ArrowDown}')
    const at = window.scrollY
    view.unmount()
    await scrollWindow(0)
    return at
  }
  const tall = vi
    .spyOn(HTMLElement.prototype, 'offsetHeight', 'get')
    .mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('load-error') ? 60 : 0
    })
  // jsdom gives the page no height, so the virtualiser would not scroll at all.
  vi.spyOn(document.documentElement, 'scrollHeight', 'get').mockReturnValue(100_000)

  const without = await bottomRow(false)
  const withBar = await bottomRow(true)

  expect(without).toBeGreaterThan(0)
  expect(withBar - without).toBe(60)
  tall.mockRestore()
  vi.restoreAllMocks()
})

test('a comic that comes back has its cover asked for again', () => {
  vi.useFakeTimers()
  const gone = () => item(0, { retry: false })
  const grid = (getItem: () => CoverItem) => (
    <CoverGrid label="Comics" total={1} getItem={getItem} onOpen={vi.fn()} onRangeChange={vi.fn()} />
  )
  const view = render(grid(gone))
  wait(120)
  fireEvent.error(document.querySelector('img')!)
  expect(document.querySelector('img')).toBeNull()

  view.rerender(grid(() => item(0)))
  wait(120)

  expect(document.querySelector('img')).toHaveAttribute('src', cover(0))
})
