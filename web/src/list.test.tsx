/** A library as a list: a table of comics, with headers that say and change the order. */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, onTestFinished, test, vi } from 'vitest'

import { expectNoViolations } from './test/axe'
import { setGridWidth } from './test/layout'
import { renderApp } from './test/render'
import { heading } from './test/screen'
import { comic, detail, json, library, Server } from './test/server'

const WHEN = '2026-03-04T12:00:00Z'
const LATER = '2026-05-06T12:00:00Z'
const short = (when: string) =>
  new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(when))

const progress = (page: number, status: 'read' | 'in_progress' | 'unread') => ({
  page,
  finished: status === 'read',
  status,
  status_changed_at: LATER,
  last_read_at: LATER,
})

function shelf(address = '/libraries/1?view=list') {
  const server = new Server()
  server.libraries = [library({ comic_count: 3 })]
  server.comics = [
    comic({ id: 1, series: 'Saga', number: '1', progress: progress(19, 'read') }),
    comic({ id: 2, progress: progress(4, 'in_progress') }),
    comic({ id: 3 }),
  ]
  server.on('GET', '/api/comics/1', () => json(detail({ id: 1 })))
  return { server, ...renderApp(address) }
}

const grid = () => screen.findByRole('grid', { name: 'Comics' })
const headers = () => screen.getAllByRole('columnheader').map((h) => h.textContent.trim())
const header = (name: string) =>
  screen.getByRole('columnheader', { name: new RegExp(name) })
const row = (title: RegExp) => screen.getByRole('link', { name: title }).closest('[role="row"]')!
const cells = (title: RegExp) =>
  within(row(title) as HTMLElement)
    .getAllByRole('gridcell')
    .map((cell) => cell.textContent)
const search = (history: ReturnType<typeof renderApp>['history']) =>
  new URLSearchParams(history.location.search)

test('each column has its header, and each comic a cell in it', async () => {
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(headers()).toEqual([
    'Title/Series▲, sorted A to Z',
    'Pages',
    'Status',
    'Status changed',
    'Last read',
    'Date added',
  ])
  expect(await grid()).toHaveAttribute('aria-colcount', '6')
  // The header is a row of the grid.
  expect(await grid()).toHaveAttribute('aria-rowcount', '4')
  expect(row(/Comic 1/)).toHaveAttribute('aria-rowindex', '2')
  expect(cells(/Comic 1/)).toEqual([
    'Comic 1 Saga #1',
    '20 pages',
    'Read',
    short(LATER),
    short(LATER),
    short(WHEN),
  ])
  expect(cells(/Comic 2/)[2]).toBe('Page 5 of 20')
  expect(cells(/Comic 3/).slice(2)).toEqual(['Unread', '–never', '–never', short(WHEN)])
  expect(row(/Comic 1/).querySelector('time')).toHaveAttribute('datetime', LATER)
  expect(row(/Comic 1/).querySelector('time')!.title).toContain('2026')
  expect(screen.getByRole('link', { name: /Comic 2/ })).toHaveAccessibleDescription('Page 5 of 20')
  await expectNoViolations()
})

test('a comic whose file has a problem says so as its status', async () => {
  const server = new Server()
  server.libraries = [library({ comic_count: 1 })]
  server.comics = [comic({ id: 1, file_status: 'missing', progress: progress(4, 'in_progress') })]
  renderApp('/libraries/1?view=list')

  await screen.findByRole('link', { name: /Comic 1/ })

  expect(cells(/Comic 1/)[2]).toBe('Missing: its file is gone')
})

test.each([
  [800, '', ['Comic', 'Status', 'Status changed', 'Last read', 'Date added']],
  [700, '', ['Comic', 'Status', 'Status changed', 'Last read']],
  [600, '', ['Comic', 'Status', 'Status changed']],
  [700, '&sort=added', ['Comic', 'Status', 'Status changed', 'Date added']],
  [358, '', ['Comic', 'Status']],
  [358, '&sort=last_read', ['Comic', 'Status', 'Last read']],
])('at %i px%s the columns are %j', async (width, sorted, expected) => {
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  setGridWidth(width)

  const names = headers().map((name) => (name.startsWith('Title/') ? 'Comic' : name))
  expect(names.map((name) => name.replace(/[▲▼]$/, ''))).toEqual(expected)
  expect(await grid()).toHaveAttribute('aria-colcount', String(expected.length))
  expect(cells(/Comic 2/)).toHaveLength(expected.length)
})

test.each([
  ['', 'Series', 'Series', 'ascending'],
  ['&sort=title', 'Series', 'Title', 'ascending'],
  ['&sort=title&order=desc', 'Series', 'Title', 'descending'],
  ['&sort=added', 'Date added', 'Date added', 'descending'],
  ['&sort=last_read&order=asc', 'Last read', 'Last read', 'ascending'],
  ['&sort=status_changed', 'Status changed', 'Status changed', 'descending'],
])('sorted by %j, the header %s says so', async (sorted, column, button, direction) => {
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  const marked = screen
    .getAllByRole('columnheader')
    .filter((h) => h.hasAttribute('aria-sort'))
  expect(marked).toHaveLength(1)
  expect(marked[0]).toBe(header(column))
  expect(marked[0]).toHaveAttribute('aria-sort', direction)
  const pressed = within(marked[0]!).getByRole('button', { name: new RegExp(`^${button}`) })
  expect(pressed).toHaveTextContent(direction === 'ascending' ? '▲' : '▼')
})

test('pressing a header sorts by it, then turns it round, keeping the focus', async () => {
  const { server, user, history } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  await user.click(screen.getByRole('button', { name: 'Last read' }))

  await waitFor(() => expect(server.asked('/api/comics').at(-1)!.get('sort')).toBe('last_read'))
  expect(server.asked('/api/comics').at(-1)!.get('order')).toBeNull()
  expect(search(history).get('sort')).toBe('last_read')
  expect(screen.getByLabelText('Sort by')).toHaveDisplayValue('Last read')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Last read' })).toHaveFocus())

  await user.keyboard('{Enter}')

  await waitFor(() => expect(search(history).get('order')).toBe('asc'))
  expect(screen.getByLabelText('Order')).toHaveDisplayValue('Oldest first')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Last read' })).toHaveFocus())
  expect(header('Last read')).toHaveAttribute('aria-sort', 'ascending')

  await user.click(screen.getByRole('button', { name: 'Series' }))

  await waitFor(() => expect(header('Series')).toHaveAttribute('aria-sort', 'ascending'))
  expect(search(history).has('sort')).toBe(false)
  expect(search(history).has('order')).toBe(false)
  await expectNoViolations()
})

test('the arrows move between comics, and leave the headers be', async () => {
  const { user } = shelf()
  const first = await screen.findByRole('link', { name: /Comic 1/ })
  act(() => first.focus())

  await user.keyboard('{ArrowDown}')
  expect(screen.getByRole('link', { name: /Comic 2/ })).toHaveFocus()

  const button = screen.getByRole('button', { name: 'Title' })
  act(() => button.focus())
  await user.keyboard('{ArrowDown}')
  expect(button).toHaveFocus()
})

test.each([
  [{}, false],
  [{ ctrlKey: true }, true],
])('a press on a date opens its comic, with %o', async (keys, elsewhere) => {
  const opened = vi.spyOn(window, 'open').mockImplementation(() => null)
  const { history } = shelf()
  await screen.findByRole('link', { name: /Comic 1/ })

  fireEvent.click(row(/Comic 1/).querySelector('time')!, keys)

  if (elsewhere) {
    expect(opened).toHaveBeenCalledWith('/comics/1', '_blank', 'noopener')
    expect(history.location.pathname).toBe('/libraries/1')
  } else {
    await waitFor(() => expect(history.location.pathname).toBe('/comics/1'))
    expect(opened).not.toHaveBeenCalled()
  }
  opened.mockRestore()
})

test('the filter names what is missing or unreadable as comics', async () => {
  shelf()
  await heading('Shelf')
  const show = await screen.findByLabelText('Show')

  expect([...show.querySelectorAll('option')].map((o) => o.textContent)).toEqual([
    'All comics',
    'Unread',
    'In progress',
    'Read',
    'Missing comics',
    'Unreadable comics',
  ])
})

test('on a phone the date says which it is', async () => {
  shelf('/libraries/1?view=list&sort=last_read')
  await screen.findByRole('link', { name: /Comic 2/ })
  expect(cells(/Comic 2/)).toContain(short(LATER))

  setGridWidth(358)

  expect(cells(/Comic 2/).at(-1)).toBe(`Last read ${short(LATER)}`)
  expect(cells(/Comic 3/).at(-1)).toBe('Last read –never')
})

/** A list whose requests fail for as long as `broken` says. */
async function breaking() {
  const shown = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const broken = { now: true }
  // Answered a little later, as over a network: the list is seen loading in between.
  shown.server.on('GET', '/api/comics', async () => {
    await new Promise((resolve) => setTimeout(resolve, 20))
    return broken.now
      ? json({ detail: 'Broken.' }, 500)
      : json({ total: 3, items: shown.server.comics })
  })
  return { ...shown, broken }
}

const tryAgain = () => screen.findByRole('button', { name: 'Try again' })

test('a sort that fails hands the focus to Try again, and back to its header once it works', async () => {
  const { server, user, broken } = await breaking()
  await user.click(screen.getByRole('button', { name: 'Date added' }))
  const again = await tryAgain()
  await waitFor(() => expect(again).toHaveFocus())

  // Failing again, it has the focus again, from the heading it was left on.
  const asked = server.asked('/api/comics').length
  await user.keyboard('{Enter}')
  await waitFor(() => expect(server.asked('/api/comics').length).toBeGreaterThan(asked))
  await waitFor(async () => expect(await tryAgain()).toHaveFocus())

  broken.now = false
  await user.keyboard('{Enter}')

  await waitFor(() =>
    expect(screen.getByRole('button', { name: /Date added/ })).toHaveFocus(),
  )
})

test('a sort that fails leaves the focus be where it is elsewhere', async () => {
  const { user } = await breaking()
  const box = screen.getByRole('searchbox')
  act(() => {
    fireEvent.click(screen.getByRole('button', { name: 'Date added' }))
    box.focus()
  })

  await tryAgain()

  expect(box).toHaveFocus()
  await user.keyboard('a')
  expect(box).toHaveValue('a')
})

test.each([
  ['', 'Series, sorted A to Z', 'Title'],
  ['&sort=title&order=desc', 'Title, sorted Z to A', 'Series'],
])('sorted by %j, the first header tells its two sorts apart', async (sorted, used, other) => {
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  const first = screen.getAllByRole('columnheader')[0]!
  expect(within(first).getByText('/')).toHaveAttribute('aria-hidden', 'true')
  expect(within(first).getByRole('button', { name: used })).toHaveAttribute('data-sorted')
  expect(within(first).getByRole('button', { name: other })).not.toHaveAttribute('data-sorted')
})

test('a page down moves by the rows in view under the header', async () => {
  const { server, user } = shelf()
  server.comics = Array.from({ length: 100 }, (_, n) => comic({ id: n + 1 }))
  // jsdom gives the page no height, so the virtualiser would not scroll at all.
  vi.spyOn(document.documentElement, 'scrollHeight', 'get').mockReturnValue(100_000)
  const link = (n: number) => screen.getByRole('link', { name: new RegExp(`^Comic ${n}( |$)`) })
  await screen.findByRole('link', { name: /^Comic 1( |$)/ })
  act(() => link(1).focus())

  await user.keyboard('{PageDown}')

  // 768 px of window, less 44 of header, holds 13 whole rows of 52.
  expect(link(14)).toHaveFocus()
  await user.keyboard('{PageUp}')
  expect(link(1)).toHaveFocus()
})

test('a slow sort does not take the focus from the search box', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  let answer = () => {}
  server.on(
    'GET',
    '/api/comics',
    () =>
      new Promise<Response>((resolve) => {
        answer = () => resolve(json({ total: 3, items: server.comics }))
      }),
  )

  await user.click(screen.getByRole('button', { name: 'Date added' }))
  await waitFor(() => expect(server.asked('/api/comics').at(-1)!.get('sort')).toBe('added'))
  const search = screen.getByRole('searchbox')
  act(() => search.focus())
  act(() => answer())

  await screen.findByRole('link', { name: /Comic 2/ })
  await waitFor(() => expect(header('Date added')).toHaveAttribute('aria-sort', 'descending'))
  expect(search).toHaveFocus()
})

/** jsdom lays nothing out, so the ruler is told how wide a column's text is. */
function measuring(wide: Record<string, number>) {
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
    configurable: true,
    get(this: HTMLElement) {
      return wide[this.dataset.column ?? this.dataset.line ?? ''] ?? 0
    },
  })
  onTestFinished(() => void Reflect.deleteProperty(HTMLElement.prototype, 'offsetWidth'))
}

test('a column is as wide as its widest text, where that is more than its usual width', async () => {
  measuring({ added: 200, last_read: 20 })
  setGridWidth(1200)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  const head = screen.getAllByRole('row')[0]!
  expect(head.style.gridTemplateColumns).toBe(
    // 200 px and two to spare, at 16 px to the rem.
    'minmax(0px, 1fr) 5rem 8rem 8.25rem 8.25rem 12.625rem',
  )
})

test('where wide text leaves too little room, a column goes', async () => {
  measuring({ status_changed: 190, last_read: 190, added: 190 })
  setGridWidth(900)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(headers()).not.toContain('Pages')
})

test.each([
  ['fits', 200, '88px'],
  ['does not', 320, '108px'],
])('a narrow row is taller where the label and date %s on a line', async (_, wide, height) => {
  measuring({ added: wide })
  setGridWidth(300)
  shelf('/libraries/1?view=list&sort=added')
  await screen.findByRole('link', { name: /Comic 2/ })

  expect((row(/Comic 2/) as HTMLElement).style.height).toBe(height)
})

test('a header pressed for a sort that failed has the focus once trying again works', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  let broken = true
  server.on('GET', '/api/comics', () =>
    broken ? json({ detail: 'Broken.' }, 500) : json({ total: 3, items: server.comics }),
  )
  await user.click(screen.getByRole('button', { name: 'Date added' }))
  const again = await screen.findByRole('button', { name: 'Try again' })

  broken = false
  await user.click(again)

  await waitFor(() => expect(screen.getByRole('button', { name: /Date added/ })).toHaveFocus())
})
