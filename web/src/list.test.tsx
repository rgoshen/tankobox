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
/** Each header's words, without what says how it is sorted. */
const headers = () =>
  screen.getAllByRole('columnheader').map((header) => {
    const words = header.cloneNode(true) as Element
    words.querySelectorAll('.sort-place, .visually-hidden').forEach((mark) => mark.remove())
    return words.textContent.trim()
  })
const header = (name: string) => screen.getByRole('columnheader', { name })
/** The triangles of a header's indicator, each by its way and whether it is solid. */
const mark = (name: string) =>
  // A header that is sorted too says so after its name.
  [...screen.getByRole('columnheader', { name: new RegExp(`^${name}`) }).querySelectorAll('svg polygon')].map(
    (triangle) => `${triangle.getAttribute('data-way')} ${triangle.getAttribute('class')}`,
  )
const BOTH = ['up outline', 'down outline']
const SORTABLE = ['Title', 'Series', 'Status changed', 'Last read', 'Date added']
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
    'Title',
    'Series',
    'Pages',
    'Status',
    'Status changed',
    'Last read',
    'Date added',
  ])
  expect(await grid()).toHaveAttribute('aria-colcount', '7')
  // The header is a row of the grid.
  expect(await grid()).toHaveAttribute('aria-rowcount', '4')
  expect(row(/Comic 1/)).toHaveAttribute('aria-rowindex', '2')
  expect(cells(/Comic 1/)).toEqual([
    'Comic 1',
    'Saga #1',
    '20 pages',
    'Read',
    short(LATER),
    short(LATER),
    short(WHEN),
  ])
  expect(cells(/Comic 2/)[3]).toBe('Page 5 of 20')
  expect(cells(/Comic 3/).slice(3)).toEqual(['Unread', '–never', '–never', short(WHEN)])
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

  expect(cells(/Comic 1/)[3]).toBe('Missing: its file is gone')
})

test('the title and the series are told apart, however a comic is named', async () => {
  const server = new Server()
  server.libraries = [library({ comic_count: 4 })]
  server.comics = [
    comic({ id: 1, title: 'The Siege', series: 'Saga', volume: '2', number: '7' }),
    comic({ id: 2, title: null, series: 'Saga', volume: '2', number: '8' }),
    comic({ id: 3, title: 'Alone', series: null }),
    comic({ id: 4, title: null, series: null, file_name: 'loose.cbz' }),
  ]
  renderApp('/libraries/1?view=list')
  await screen.findByRole('link', { name: /Siege/ })

  expect(cells(/Siege/).slice(0, 2)).toEqual(['The Siege', 'Saga Vol. 2 #7'])
  expect(cells(/#8/).slice(0, 2)).toEqual(['Saga Vol. 2 #8', 'Saga'])
  expect(cells(/Alone/).slice(0, 2)).toEqual(['Alone', '–No series'])
  expect(cells(/loose/).slice(0, 2)).toEqual(['loose.cbz', '–No series'])
  expect(screen.getByRole('link', { name: 'The Siege' })).toBeVisible()
  // Each is whole where it may be cut short: the title's own span says it, and the link, which
  // is under the pointer elsewhere in the row, says the series too.
  expect(screen.getByText('The Siege')).toHaveAttribute('title', 'The Siege')
  expect(screen.getByRole('link', { name: 'The Siege' })).toHaveAttribute(
    'title',
    'The Siege\nSaga Vol. 2 #7',
  )
  await expectNoViolations()
})

test('a volume and number stay apart from the name, so that only the name is cut', async () => {
  const server = new Server()
  server.libraries = [library({ comic_count: 2 })]
  server.comics = [
    comic({ id: 1, title: 'The Siege', series: 'Saga', volume: '2', number: '7' }),
    comic({ id: 2, title: null, series: 'Saga', volume: '2', number: '8' }),
  ]
  renderApp('/libraries/1?view=list')
  await screen.findByRole('link', { name: 'Saga Vol. 2 #8' })

  const parts = (cell: Element) =>
    ['.name-cut', '.name-keep'].map((part) => cell.querySelector(part)?.textContent)
  const cell = (title: RegExp, n: number) =>
    row(title).querySelectorAll('[role="gridcell"]')[n]!
  expect(parts(cell(/#8/, 0))).toEqual(['Saga', 'Vol. 2 #8'])
  expect(parts(cell(/Siege/, 1))).toEqual(['Saga', 'Vol. 2 #7'])
  // Either way the script runs: a name in Arabic is cut at its end, not its start.
  expect(cell(/Siege/, 1).querySelector('.name-cut')).toHaveAttribute('dir', 'auto')
  // Under the title, on two lines.
  setGridWidth(358)
  expect(parts(row(/Siege/))).toEqual(['Saga', 'Vol. 2 #7'])
  await expectNoViolations()
})

test.each([
  [1000, '', 'Title,Series,Pages,Status,Status changed,Last read,Date added'],
  [950, '', 'Title,Series,Status,Status changed,Last read,Date added'],
  [800, '', 'Title,Series,Status,Status changed,Last read'],
  [700, '', 'Title,Series,Status,Status changed'],
  [600, '', 'Title,Series,Status'],
  [700, '&sort=added', 'Title,Series,Status,Date added'],
  // A sorted column is kept while an unsorted one can go.
  [700, '&sort=added,last_read', 'Title,Status,Last read,Date added'],
  [800, '&sort=added,last_read', 'Title,Series,Status,Last read,Date added'],
  // Where the sorted don't all fit, the later ones go first.
  [680, '&sort=added,last_read,status_changed', 'Title,Status,Last read,Date added'],
  // On a phone, only the main sort's column.
  [358, '&sort=added,last_read', 'Title,Status,Date added'],
  [358, '&sort=title,added', 'Title,Status'],
  // The series goes last, but not if it is the sort.
  [600, '&sort=added', 'Title,Status,Date added'],
  [600, '&sort=series', 'Title,Series,Status'],
  [358, '', 'Title,Status'],
  [358, '&sort=series', 'Title,Series,Status'],
  [358, '&sort=title', 'Title,Status'],
  [358, '&sort=last_read', 'Title,Status,Last read'],
])('at %i px%s the columns are %s', async (width, sorted, expected) => {
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  setGridWidth(width)

  expect(headers().join()).toBe(expected)
  const columns = expected.split(',').length
  expect(await grid()).toHaveAttribute('aria-colcount', String(columns))
  expect(cells(/Comic 2/)).toHaveLength(columns)
})

test.each([
  [1000, '', ['Comic 1', 'Saga #1']],
  // No column for it: under the title.
  [600, '&sort=added', ['Comic 1 Saga #1']],
  [358, '&sort=title', ['Comic 1 Saga #1']],
  // On two lines it is under the title still, as the Series column's cell.
  [358, '&sort=series', ['Comic 1', 'Saga #1']],
])('at %i px%s the series is said once', async (width, sorted, expected) => {
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  setGridWidth(width)

  expect(cells(/Comic 1/).slice(0, expected.length)).toEqual(expected)
  expect(row(/Comic 1/).textContent.split('Saga #1')).toHaveLength(2)
})

test('on two lines a series that the title says is heard, not seen again', async () => {
  const server = new Server()
  server.libraries = [library({ comic_count: 1 })]
  server.comics = [comic({ id: 1, title: null, series: 'Saga', number: '8' })]
  renderApp('/libraries/1?view=list&sort=series')
  await screen.findByRole('link', { name: /Saga #8/ })

  setGridWidth(358)

  const series = row(/Saga #8/).querySelector('.cell-series > span')!
  expect(series).toHaveTextContent('Saga')
  expect(series).toHaveClass('visually-hidden')
})

test.each([
  ['&sort=series', 'Series', 'ascending', 'up solid'],
  // As an older address has a series list turned round.
  ['&order=desc', 'Series', 'descending', 'down solid'],
  ['&sort=title', 'Title', 'ascending', 'up solid'],
  ['&sort=title&order=desc', 'Title', 'descending', 'down solid'],
  ['&sort=added', 'Date added', 'descending', 'down solid'],
  ['&sort=last_read&order=asc', 'Last read', 'ascending', 'up solid'],
  ['&sort=status_changed', 'Status changed', 'descending', 'down solid'],
])('sorted by %j, only the header %s says so', async (sorted, column, direction, triangle) => {
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  const marked = screen
    .getAllByRole('columnheader')
    .filter((h) => h.hasAttribute('aria-sort'))
  expect(marked).toHaveLength(1)
  expect(marked[0]).toBe(header(column))
  expect(marked[0]).toHaveAttribute('aria-sort', direction)
  for (const name of SORTABLE) {
    expect(mark(name), name).toEqual(name === column ? [triangle] : BOTH)
    const button = within(header(name)).getByRole('button', { name })
    expect(button.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
    expect(button.hasAttribute('data-sorted'), name).toBe(name === column)
  }
  for (const name of ['Pages', 'Status']) {
    expect(header(name).querySelector('button, svg')).toBeNull()
  }
})

const asked = (server: Server, name: string) =>
  server.asked('/api/comics').at(-1)!.getAll(name)
const columnHeader = (name: string) =>
  screen.getByRole('columnheader', { name: new RegExp(`^${name}`) })
const sortButton = (name: string) => within(columnHeader(name)).getByRole('button')
const press = async (user: ReturnType<typeof renderApp>['user'], name: string) => {
  // The list is drawn anew for each sort.
  const head = await screen.findByRole('columnheader', { name: new RegExp(`^${name}`) })
  await user.click(within(head).getByRole('button'))
}
const sortedHeaders = () =>
  screen.getAllByRole('columnheader').filter((h) => h.hasAttribute('aria-sort'))
/** The number beside a header's triangle, which says its place among the sorts. */
const place = (name: string) => sortButton(name).querySelector('.sort-place')!.textContent
const said = () => screen.getByTestId('sorting').textContent

test('with nothing sorted, every header shows both ways', async () => {
  const { server } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(sortedHeaders()).toEqual([])
  for (const name of SORTABLE) {
    expect(mark(name), name).toEqual(BOTH)
    expect(place(name), name).toBe('')
  }
  // The library's usual order, which is by series.
  expect(asked(server, 'sort')).toEqual(['series'])
  expect(asked(server, 'order')).toEqual([])
  expect(said()).toBe('')
  await expectNoViolations()
})

test('each press goes up, then down, then off, keeping the focus', async () => {
  const { server, user, history } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  await press(user, 'Last read')

  // Up first, for dates too.
  await waitFor(() => expect(asked(server, 'order')).toEqual(['asc']))
  expect(asked(server, 'sort')).toEqual(['last_read'])
  expect(search(history).get('sort')).toBe('last_read')
  await waitFor(() => expect(sortButton('Last read')).toHaveFocus())
  expect(columnHeader('Last read')).toHaveAttribute('aria-sort', 'ascending')
  expect(said()).toBe('Sorted by Last read ascending')

  await user.keyboard('{Enter}')

  await waitFor(() =>
    expect(columnHeader('Last read')).toHaveAttribute('aria-sort', 'descending'),
  )
  expect(mark('Last read')).toEqual(['down solid'])
  await waitFor(() => expect(sortButton('Last read')).toHaveFocus())
  expect(said()).toBe('Sorted by Last read descending')

  await user.keyboard('{Enter}')

  await waitFor(() => expect(sortedHeaders()).toEqual([]))
  expect(mark('Last read')).toEqual(BOTH)
  expect(search(history).has('sort')).toBe(false)
  expect(search(history).has('order')).toBe(false)
  await waitFor(() => expect(sortButton('Last read')).toHaveFocus())
  expect(said()).toBe('Not sorted: library order')
})

test('presses on other headers add sorts, turn them and take them out', async () => {
  const { server, user, history } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  // Sorting leaves no step to go back through.
  const steps = history.length

  await press(user, 'Series')
  await waitFor(() => expect(sortedHeaders()).toHaveLength(1))
  // Alone, a sort needs no number, and no offset from UTC.
  expect(place('Series')).toBe('')
  expect(asked(server, 'utc_offset')).toEqual([])

  await press(user, 'Title')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['series', 'title']))
  await press(user, 'Date added')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['series', 'title', 'added']))
  expect(asked(server, 'order')).toEqual(['asc', 'asc', 'asc'])
  expect(asked(server, 'utc_offset')).toEqual([String(-new Date().getTimezoneOffset())])

  // Turning one round keeps its place.
  await press(user, 'Title')
  await waitFor(() => expect(asked(server, 'order')).toEqual(['asc', 'desc', 'asc']))
  await screen.findByRole('link', { name: /Comic 2/ })
  expect(['Series', 'Title', 'Date added'].map(place)).toEqual(['1', '2', '3'])
  expect(sortedHeaders()).toEqual([columnHeader('Series')])
  expect(sortButton('Title')).toHaveAccessibleName('Title, sorted descending, sort 2')
  expect(sortButton('Date added')).toHaveAccessibleName('Date added, sorted ascending, sort 3')
  expect(sortButton('Series')).toHaveAccessibleName('Series')
  expect(sortButton('Title').querySelector('.sort-place')).toHaveAttribute('aria-hidden', 'true')
  expect(mark('Title')).toEqual(['down solid'])
  expect(said()).toBe(
    'Sorted by Series ascending, then Title descending, then Date added ascending',
  )
  await expectNoViolations()

  // Taking the middle one out closes the gap.
  await press(user, 'Title')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['series', 'added']))
  await screen.findByRole('link', { name: /Comic 2/ })
  expect(['Series', 'Title', 'Date added'].map(place)).toEqual(['1', '', '2'])
  expect(search(history).get('sort')).toBe('series,added')
  expect(history.length).toBe(steps)

  // Taking the main one out hands its place on.
  await press(user, 'Series')
  await waitFor(() => expect(asked(server, 'order')).toEqual(['desc', 'asc']))
  await press(user, 'Series')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['added']))
  await screen.findByRole('link', { name: /Comic 2/ })
  expect(sortedHeaders()).toEqual([columnHeader('Date added')])
})

test.each([
  ['sort=series,title&order=asc,desc', ['series', 'title'], ['asc', 'desc']],
  // Several are asked for with every order, even where each goes as usual.
  ['sort=added,title', ['added', 'title'], ['desc', 'asc']],
  ['sort=added', ['added'], []],
  // What can't be read is left out, with the order that goes with it.
  ['sort=size,title,title,added&order=asc,desc,asc,asc', ['title', 'added'], ['desc', 'asc']],
  ['sort=,&order=up', ['series'], []],
])('the address %j sorts by %o', async (query, sorts, orders) => {
  const { server } = shelf(`/libraries/1?view=list&${query}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(asked(server, 'sort')).toEqual(sorts)
  expect(asked(server, 'order')).toEqual(orders)
})

test('the server is told how far ahead of UTC this clock is', async () => {
  // Neither UTC nor a whole number of hours from it, and ahead, where the sign shows.
  vi.stubEnv('TZ', 'Asia/Kolkata')
  onTestFinished(() => void vi.unstubAllEnvs())
  const { server } = shelf('/libraries/1?view=list&sort=added,title')
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(asked(server, 'utc_offset')).toEqual(['330'])
})

test('covers are in the same order as the list', async () => {
  const { server } = shelf('/libraries/1?sort=series,title&order=asc,desc')
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(asked(server, 'sort')).toEqual(['series', 'title'])
  expect(screen.getByLabelText('Sort by')).toHaveDisplayValue('Series')
})

test('the boxes show the main sort, and a choice there replaces them all', async () => {
  const { server, user } = shelf('/libraries/1?sort=series,title&order=desc,asc')
  await screen.findByRole('link', { name: /Comic 2/ })
  expect(screen.getByLabelText('Order')).toHaveDisplayValue('Z to A')

  await user.selectOptions(screen.getByLabelText('Order'), 'A to Z')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['series']))

  await user.selectOptions(screen.getByLabelText('Sort by'), 'Date added')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['added']))
  expect(screen.getByLabelText('Order')).toHaveDisplayValue('Newest first')

  await user.selectOptions(screen.getByLabelText('Sort by'), 'Library order')
  await waitFor(() => expect(asked(server, 'sort')).toEqual(['series']))
  expect(screen.getByLabelText('Sort by')).toHaveDisplayValue('Library order')
  expect(screen.getByLabelText('Order')).toBeDisabled()
  await expectNoViolations()
})

test('where a press takes away its own column, the focus goes to the title’s header', async () => {
  const { user } = shelf('/libraries/1?view=list&sort=added&order=desc')
  await screen.findByRole('link', { name: /Comic 2/ })
  setGridWidth(358)

  await press(user, 'Date added')

  await waitFor(() => expect(headers()).toEqual(['Title', 'Status']))
  await waitFor(() => expect(sortButton('Title')).toHaveFocus())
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
  ['date', 'time', {}, false],
  ['date', 'time', { ctrlKey: true }, true],
])('a press on a %s opens its comic (%s, %o)', async (_, part, keys, elsewhere) => {
  const opened = vi.spyOn(window, 'open').mockImplementation(() => null)
  const { history } = shelf()
  await screen.findByRole('link', { name: /Comic 1/ })

  fireEvent.click(row(/Comic 1/).querySelector(part)!, keys)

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
  await waitFor(() => expect(header('Date added')).toHaveAttribute('aria-sort', 'ascending'))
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
    'minmax(0px, 3fr) minmax(0px, 2fr) 5rem 8rem 8.25rem 8.25rem 12.625rem',
  )
})

test('where wide text leaves too little room, a column goes', async () => {
  measuring({ status_changed: 190, last_read: 190, added: 190 })
  setGridWidth(1000)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(headers()).not.toContain('Pages')
})

test('the status column is wide enough for its longest text on two lines', async () => {
  // Ten pixels a letter of the longest line that is drawn.
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
    configurable: true,
    get(this: HTMLElement) {
      if (this.dataset.column !== 'status') return 0
      return 10 * Math.max(...this.dataset.text!.split('\n').map((line) => line.length))
    },
  })
  onTestFinished(() => void Reflect.deleteProperty(HTMLElement.prototype, 'offsetWidth'))
  setGridWidth(1200)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  // "Unreadable: it" over "can’t be opened": 150 px and two to spare, at 16 px to the rem.
  expect(screen.getAllByRole('row')[0]!.style.gridTemplateColumns).toContain(' 9.5rem ')
})

test.each([
  ['fits', 200, '88px'],
  ['does not', 320, '116px'],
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

test.each([
  ['share a line', 60, '88px'],
  // Title, series, status and date, a line each, with 4 px to spare above and below.
  ['cannot', 150, '92px'],
])('a narrow row has room where status and date %s', async (_, status, height) => {
  measuring({ added: 200, status })
  setGridWidth(300)
  shelf('/libraries/1?view=list&sort=added')
  await screen.findByRole('link', { name: /Comic 2/ })

  expect((row(/Comic 2/) as HTMLElement).style.height).toBe(height)
})

const boxes = () =>
  ['Sort by', 'Order'].map((label) => screen.queryByLabelText(label) !== null)

// Title 12, series 8, status 8 and three dates of 8.25 rem, with 0.75 between: 904 px.
test.each([
  [1000, false],
  [904, false],
  [903, true],
  [358, true],
])('at %i px the list has the sort boxes only if a column to sort by is gone', async (width, there) => {
  shelf('/libraries/1?view=list&sort=title')
  await screen.findByRole('link', { name: /Comic 2/ })

  setGridWidth(width)

  expect(boxes()).toEqual([there, there])
  expect(SORTABLE.every((name) => headers().includes(name))).toBe(!there)
  // The others stay at every width.
  expect(screen.getByLabelText('View')).toBeVisible()
  expect(screen.getByLabelText('Show')).toBeVisible()
  await expectNoViolations()
})

test('covers, which have no headers, always have the sort boxes', async () => {
  shelf('/libraries/1')
  await screen.findByRole('link', { name: /Comic 2/ })
  setGridWidth(1200)

  expect(boxes()).toEqual([true, true])
})

test('wide text brings the sort boxes back sooner', async () => {
  measuring({ added: 300 })
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })

  expect(headers()).not.toContain('Date added')
  expect(boxes()).toEqual([true, true])
})

test.each(['Sort by', 'Order'])(
  'where a resize takes away the box %j with the focus, the view box has it',
  async (label) => {
    setGridWidth(600)
    shelf('/libraries/1?view=list&sort=title')
    await screen.findByRole('link', { name: /Comic 2/ })
    act(() => screen.getByLabelText(label).focus())

    setGridWidth(1000)

    expect(screen.queryByLabelText(label)).toBeNull()
    expect(screen.getByLabelText('View')).toHaveFocus()
  },
)

test('a resize leaves the focus be where it is elsewhere', async () => {
  setGridWidth(600)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const search = screen.getByRole('searchbox')
  act(() => search.focus())

  setGridWidth(1000)

  expect(search).toHaveFocus()
})

/** From now on the server keeps its answers, until each is given. */
function holding(server: Server) {
  const held: { query: URLSearchParams; answer: (...titles: string[]) => void; fail: () => void }[] =
    []
  server.on('GET', '/api/comics', (request) => {
    const query = new URLSearchParams(request.url.split('?')[1])
    return new Promise<Response>((resolve) => {
      held.push({
        query,
        answer: (...titles) => {
          const items = titles.map((title) =>
            server.comics.find((one) => one.title === title),
          ) as Server['comics']
          act(() => resolve(json({ total: items.length, items })))
        },
        fail: () => act(() => resolve(json({ detail: 'No.' }, 500))),
      })
    })
  })
  return held
}

const titles = () =>
  screen
    .getAllByRole('row')
    .slice(1)
    .map((row) => within(row).getByRole('link').textContent.trim())

test('while a new sort loads, the last rows and the headers stay, marked busy', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)
  const before = titles()

  await user.click(sortButton('Date added'))

  expect(header('Date added')).toHaveAttribute('aria-sort', 'ascending')
  expect(titles()).toEqual(before)
  expect(await grid()).toHaveAttribute('aria-busy', 'true')
  expect(sortButton('Date added')).toHaveFocus()
  expect(screen.queryByText('Loading…')).toBeNull()
  await waitFor(() => expect(held).toHaveLength(1))
  held[0]!.answer('Comic 3', 'Comic 2', 'Comic 1')

  await waitFor(() => expect(titles()[0]).toContain('Comic 3'))
  expect(await grid()).not.toHaveAttribute('aria-busy')
  expect(sortButton('Date added')).toHaveFocus()
  // A sort is not a new search, so no count is read out.
  expect(screen.getByTestId('results')).toBeEmptyDOMElement()
})

test('a second press while the sort loads goes on to the next, and a late answer to the first changes nothing', async () => {
  const { server, user, history } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)

  await user.click(sortButton('Date added'))
  await user.keyboard('{Enter}')

  expect(header('Date added')).toHaveAttribute('aria-sort', 'descending')
  expect(search(history).get('sort')).toBe('added')
  await waitFor(() => expect(held).toHaveLength(2))
  held[1]!.answer('Comic 2', 'Comic 3', 'Comic 1')
  held[0]!.answer('Comic 3', 'Comic 2', 'Comic 1')

  await waitFor(() => expect(titles()[0]).toContain('Comic 2'))
  expect(header('Date added')).toHaveAttribute('aria-sort', 'descending')
  expect(sortButton('Date added')).toHaveFocus()
})

test('a new search or filter does not keep the rows of the last one', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  holding(server)

  await user.selectOptions(screen.getByLabelText('Show'), 'Unread')

  expect(screen.queryByRole('grid')).toBeNull()
  expect(screen.getByText('Loading…')).toBeInTheDocument()
})

test('a sort that fails shows the error, without the rows of the last one', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)

  await user.click(sortButton('Date added'))
  await waitFor(() => expect(held).toHaveLength(1))
  held[0]!.fail()

  const again = await screen.findByRole('button', { name: 'Try again' })
  expect(screen.queryByRole('grid')).toBeNull()

  // The same sort is asked for again, and its list has the headers back.
  await user.click(again)
  await waitFor(() => expect(held).toHaveLength(2))
  expect(held[1]!.query.get('sort')).toBe('added')
  held[1]!.answer('Comic 3', 'Comic 2', 'Comic 1')
  await grid()
  expect(header('Date added')).toHaveAttribute('aria-sort', 'ascending')
})

test('a sort that fails hands the focus to Try again, and back to its header once it works', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)
  await user.click(sortButton('Date added'))
  await waitFor(() => expect(held).toHaveLength(1))
  held[0]!.fail()
  const again = await screen.findByRole('button', { name: 'Try again' })
  await waitFor(() => expect(again).toHaveFocus())

  // Failing again, it has the focus again, from the heading it was left on.
  await user.keyboard('{Enter}')
  await waitFor(() => expect(held).toHaveLength(2))
  held[1]!.fail()
  const still = await screen.findByRole('button', { name: 'Try again' })
  await waitFor(() => expect(still).toHaveFocus())

  await user.keyboard('{Enter}')
  await waitFor(() => expect(held).toHaveLength(3))
  held[2]!.answer('Comic 3', 'Comic 2', 'Comic 1')

  await waitFor(() => expect(sortButton('Date added')).toHaveFocus())
})

test('a sort that fails leaves the focus be where it is elsewhere', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)
  await user.click(sortButton('Date added'))
  await waitFor(() => expect(held).toHaveLength(1))
  const box = screen.getByRole('searchbox')
  act(() => box.focus())

  held[0]!.fail()

  await screen.findByRole('button', { name: 'Try again' })
  expect(box).toHaveFocus()
})

test('a row left by a sort that failed does not take the focus from a later search', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)
  await user.click(sortButton('Date added'))
  await waitFor(() => expect(held).toHaveLength(1))
  act(() => screen.getByRole('link', { name: /Comic 1/ }).focus())
  held[0]!.fail()
  await screen.findByRole('button', { name: 'Try again' })

  const box = screen.getByRole('searchbox')
  await user.type(box, 'comic{Enter}')
  await waitFor(() => expect(held).toHaveLength(2))
  held[1]!.answer('Comic 1', 'Comic 2', 'Comic 3')

  await grid()
  expect(box).toHaveFocus()
})

test('a sort that keeps failing can be changed by the boxes, which go once a list is back', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)
  expect(screen.queryByLabelText('Sort by')).toBeNull()
  await user.click(sortButton('Date added'))
  await waitFor(() => expect(held).toHaveLength(1))
  held[0]!.fail()

  await user.selectOptions(await screen.findByLabelText('Sort by'), 'Title')
  await waitFor(() => expect(held).toHaveLength(2))
  // Still there while the next is on its way.
  expect(screen.getByLabelText('Sort by')).toHaveFocus()
  held[1]!.answer('Comic 1', 'Comic 2', 'Comic 3')

  await grid()
  await waitFor(() => expect(screen.queryByLabelText('Sort by')).toBeNull())
  expect(screen.getByLabelText('View')).toHaveFocus()
})

test('the focus on a row while a sort loads is on a row when it has', async () => {
  const { server, user } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const held = holding(server)
  await user.click(sortButton('Date added'))
  await waitFor(() => expect(held).toHaveLength(1))
  act(() => screen.getByRole('link', { name: /Comic 1/ }).focus())

  held[0]!.answer('Comic 3', 'Comic 2', 'Comic 1')

  await waitFor(() => expect(screen.getByRole('link', { name: /Comic 3/ })).toHaveFocus())
})

test('two presses before anything is drawn again both count', async () => {
  const { history } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const button = sortButton('Date added')

  act(() => {
    fireEvent.click(button)
    fireEvent.click(button)
  })

  await waitFor(() =>
    expect(header('Date added')).toHaveAttribute('aria-sort', 'descending'),
  )
  expect(search(history).get('sort')).toBe('added')
})

test('presses on two headers before anything is drawn again both count', async () => {
  const { history } = shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  const added = sortButton('Date added')
  const title = sortButton('Title')

  act(() => {
    fireEvent.click(added)
    fireEvent.click(title)
  })

  await waitFor(() => expect(search(history).get('sort')).toBe('added,title'))
})

test.each(['Title', 'Date added'])(
  'on two lines the focus on the header %s stays with the headers',
  async (name) => {
    setGridWidth(1400)
    shelf()
    await screen.findByRole('link', { name: /Comic 2/ })
    act(() => sortButton(name).focus())

    setGridWidth(358)

    expect(sortButton('Title')).toHaveFocus()
  },
)

test('a width that changed no row leaves no focus to take later', async () => {
  setGridWidth(1400)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  act(() => screen.getByRole('link', { name: /Comic 2/ }).focus())
  // Wide both times, so no row changes its height.
  setGridWidth(1200)
  act(() => sortButton('Title').focus())

  setGridWidth(358)

  expect(sortButton('Title')).toHaveFocus()
})

test('where a resize takes away the header with the focus, the title header has it', async () => {
  setGridWidth(1400)
  shelf()
  await screen.findByRole('link', { name: /Comic 2/ })
  act(() => sortButton('Date added').focus())

  setGridWidth(600)

  expect(screen.queryByRole('columnheader', { name: 'Date added' })).toBeNull()
  expect(sortButton('Title')).toHaveFocus()
})

test('"All series" keeps the sorts', async () => {
  const { user, history } = shelf('/libraries/1?view=list&series=Saga&sort=added&order=desc')
  await screen.findByRole('link', { name: /Comic 1|Saga/ })

  await user.click(screen.getByRole('link', { name: 'All series' }))

  expect(search(history).get('view')).toBe('series')
  expect(search(history).get('sort')).toBe('added')
  expect(search(history).get('order')).toBeNull()
})

test.each([
  ['', 0],
  ['&sort=title', 0],
  ['&sort=title,added', 3],
])('a narrow header keeps room for a place number only for several sorts (%s)', async (sorted, rooms) => {
  setGridWidth(358)
  shelf(`/libraries/1?view=list${sorted}`)
  await screen.findByRole('link', { name: /Comic 2/ })

  const places = screen.getAllByRole('row')[0]!.querySelectorAll('.sort-place')

  expect(places.length > 0).toBe(rooms > 0)
})
