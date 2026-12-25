import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { expectNoViolations } from './test/axe'
import { FakeEventSource } from './test/events'
import { scrollWindow, setGridWidth, setGridTop } from './test/layout'
import { renderApp } from './test/render'
import { heading } from './test/screen'
import { comic, detail, job, json, library, Server } from './test/server'

const many = (count: number) => Array.from({ length: count }, (_, n) => comic({ id: n + 1 }))

function shelf(comics = many(3), changes: Parameters<typeof library>[0] = {}) {
  const server = new Server()
  server.libraries = [library({ comic_count: comics.length, ...changes })]
  server.comics = comics
  return server
}

const link = (name: string | RegExp) => screen.findByRole('link', { name })
const grid = () => screen.findByRole('grid', { name: 'Comics' })
const offsets = (server: Server) => server.asked('/api/comics').map((q) => q.get('offset'))

test('a library with comics can be browsed from the list of libraries', async () => {
  shelf()
  const { user, history } = renderApp('/')

  await user.click(await screen.findByRole('link', { name: 'Browse comics' }))

  await heading('Shelf')
  expect(history.location.pathname).toBe('/libraries/1')
  expect(await link(/Comic 2/)).toHaveAttribute('href', '/comics/2')
  expect(screen.getByText('3 comics')).toBeInTheDocument()
  await expectNoViolations()
})

test('a library with no comics offers no browsing', async () => {
  shelf([], { comic_count: 0 })
  renderApp('/')

  await screen.findByRole('article', { name: 'Shelf' })

  expect(screen.queryByRole('link', { name: 'Browse comics' })).not.toBeInTheDocument()
})

test('asks for this library’s comics, 200 at a time, as they come into view', async () => {
  const server = shelf(many(20_000))
  const { user } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  expect(offsets(server)).toEqual(['0'])
  expect(server.asked('/api/comics')[0]!.get('limit')).toBe('200')
  expect(server.asked('/api/comics')[0]!.get('library')).toBe('1')

  await scrollWindow(100_000)
  await waitFor(() => expect(offsets(server).length).toBeGreaterThan(1))
  expect(offsets(server).length).toBeLessThan(4)

  // The last comic, by keyboard.
  const first = screen.getByRole('grid').querySelector<HTMLElement>('a[tabindex="0"]')!
  act(() => first.focus())
  await user.keyboard('{Control>}{End}{/Control}')
  await waitFor(() => expect(offsets(server)).toContain('19800'))
  await waitFor(() => expect(document.activeElement).toHaveTextContent('Comic 20000'))
  expect(document.activeElement).toHaveAttribute('href', '/comics/20000')
})

test('a comic listed on two pages is shown once', async () => {
  const server = shelf(many(300))
  server.on('GET', '/api/comics', (request) => {
    const offset = Number(new URLSearchParams(request.url.split('?')[1]).get('offset'))
    // Something was added between the two requests: the second page repeats the first's last.
    const from = offset ? offset - 1 : 0
    return json({ total: 300, items: server.comics.slice(from, from + 200) })
  })
  renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)

  setGridWidth(161)
  await act(() => Promise.resolve())
  const rowHeight = parseFloat(screen.getAllByRole('row')[0]!.style.height)
  await scrollWindow(199 * rowHeight)

  await link(/Comic 201 Unread$/)
  expect(screen.getAllByRole('link', { name: /Comic 200 Unread$/ })).toHaveLength(1)
})

test('search waits 250 ms and ignores older replies', async () => {
  const server = shelf([comic({ id: 1, title: 'Alpha' }), comic({ id: 2, title: 'Beta' })])
  const { user } = renderApp('/libraries/1')
  await link('Alpha Unread')
  let answerSlow = () => {}
  server.on('GET', '/api/comics', (request) => {
    const q = new URLSearchParams(request.url.split('?')[1]).get('q')
    const answer = json({ total: 1, items: [server.comics[q === 'a' ? 0 : 1]] })
    return q === 'a'
      ? new Promise((resolve) => (answerSlow = () => resolve(answer)))
      : Promise.resolve(answer)
  })
  const asked = () => server.asked('/api/comics').flatMap((q) => q.get('q') ?? [])
  const box = screen.getByRole('searchbox', { name: 'Search' })

  await user.type(box, 'a')
  await new Promise((resolve) => setTimeout(resolve, 150))
  expect(asked()).toEqual([])
  await waitFor(() => expect(asked()).toEqual(['a']))
  await user.type(box, 'b')
  await link('Beta Unread')
  expect(asked()).toEqual(['a', 'ab'])
  act(() => answerSlow())
  await act(() => Promise.resolve())

  expect(screen.getByRole('link', { name: 'Beta Unread' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /Alpha/ })).not.toBeInTheDocument()
})

test('the number of results is announced after a search, not at every key', async () => {
  shelf()
  const { user } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  const status = screen.getByTestId('results')
  expect(status).toHaveAttribute('role', 'status')
  expect(status).toBeEmptyDOMElement()

  await user.type(screen.getByRole('searchbox'), 'comic 2')
  expect(status).toBeEmptyDOMElement()

  await waitFor(() => expect(status).toHaveTextContent('1 comic'))
})

test('view, sort and search are kept in the URL', async () => {
  const server = shelf()
  const { user, history } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  const search = () => new URLSearchParams(history.location.search)
  const last = () => server.asked('/api/comics').at(-1)!

  await user.selectOptions(screen.getByLabelText('Sort by'), 'Date added')
  await waitFor(() => expect(last().get('sort')).toBe('added'))
  expect(search().get('sort')).toBe('added')
  // The order that goes without saying is left out.
  expect(search().has('order')).toBe(false)
  expect(screen.getByLabelText('Order')).toHaveDisplayValue('Newest first')

  await user.selectOptions(screen.getByLabelText('Order'), 'Oldest first')
  await waitFor(() => expect(last().get('order')).toBe('asc'))
  expect(search().get('order')).toBe('asc')

  await user.selectOptions(screen.getByLabelText('Show'), 'Unread')
  await waitFor(() => expect(last().get('status')).toBe('unread'))
  await user.type(screen.getByRole('searchbox'), 'comic{Enter}')
  expect(search().get('q')).toBe('comic')
  expect(search().get('status')).toBe('unread')
  // Changes of the same list leave no steps to go back through.
  expect(history.length).toBe(1)
})

test('a URL opens the list it describes', async () => {
  const server = shelf()
  renderApp('/libraries/1?sort=title&order=desc&status=read&q=123')

  await screen.findByText('No comics match.')

  const asked = server.asked('/api/comics')[0]!
  expect(Object.fromEntries(asked)).toMatchObject({
    sort: 'title',
    order: 'desc',
    status: 'read',
    q: '123',
  })
  expect(screen.getByRole('searchbox')).toHaveValue('123')
  expect(screen.getByLabelText('Show')).toHaveDisplayValue('Read')
})

test('a URL with words the server would refuse is read without them', async () => {
  const server = shelf()
  renderApp('/libraries/1?sort=size&status=lost&view=wall')

  await link(/Comic 1 Unread$/)

  expect(server.asked('/api/comics')[0]!.get('sort')).toBe('series')
  expect(server.asked('/api/comics')[0]!.has('status')).toBe(false)
})

test('going back restores the scroll position', async () => {
  shelf(many(2000))
  const { history, user } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  await scrollWindow(20_000)
  const seen = await link(/Comic 370 Unread$/)

  await user.click(seen)
  await waitFor(() => expect(history.location.pathname).toBe('/comics/370'))
  await scrollWindow(0)
  act(() => history.back())

  await grid()
  await waitFor(() => expect(window.scrollY).toBe(20_000))
  // The tab stop is where it was left, and the heading has the focus.
  expect(await link(/Comic 370 Unread$/)).toHaveAttribute('tabindex', '0')
  expect(screen.getByRole('heading', { level: 1 })).toHaveFocus()
})

// What is above the grid can differ on the way back, as when the count of comics is known by then.
test.each([
  ['the same', 265, 265],
  ['more', 265, 290],
])(
  'a list never scrolled is still at the top on going back, with %s above it',
  async (_what, before, after) => {
    setGridTop(before)
    shelf(many(2000))
    const { history, user } = renderApp('/libraries/1')

    await user.click(await link(/Comic 1 Unread$/))
    await waitFor(() => expect(history.location.pathname).toBe('/comics/1'))
    setGridTop(after)
    act(() => history.back())
    await link(/Comic 1 Unread$/)

    expect(window.scrollY).toBe(0)
  },
)

test('a list scrolled only a little, with the heading half in view, is found there again', async () => {
  setGridTop(265)
  shelf(many(2000))
  const { history, user } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  await scrollWindow(100)

  await user.click(await link(/Comic 1 Unread$/))
  await waitFor(() => expect(history.location.pathname).toBe('/comics/1'))
  await scrollWindow(0)
  act(() => history.back())

  await grid()
  await waitFor(() => expect(window.scrollY).toBe(100))
})

test('a list opened anew starts at the top', async () => {
  shelf(many(2000))
  const { user } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  await scrollWindow(20_000)

  await user.selectOptions(screen.getByLabelText('Sort by'), 'Title')

  await waitFor(() => expect(window.scrollY).toBe(0))
})

test('comics can be sorted by when their status changed, newest first', async () => {
  const server = shelf(many(3))
  const { user, history } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)

  await user.selectOptions(screen.getByLabelText('Sort by'), 'Status changed')

  await waitFor(() => expect(server.asked('/api/comics').at(-1)?.get('sort')).toBe('status_changed'))
  expect(history.location.search).toContain('sort=status_changed')
  expect(screen.getByLabelText('Order')).toHaveDisplayValue('Newest first')
})

test('missing and unreadable comics show a text label and reason', async () => {
  shelf([
    comic({ id: 1, file_status: 'missing' }),
    comic({ id: 2, file_status: 'unreadable', fingerprint: null }),
    comic({
      id: 3,
      progress: { page: 4, finished: false, status: 'in_progress', status_changed_at: null, last_read_at: '2026-01-01T00:00:00Z' },
    }),
    comic({
      id: 4,
      progress: { page: 19, finished: true, status: 'read', status_changed_at: null, last_read_at: '2026-01-01T00:00:00Z' },
    }),
    comic({
      id: 5,
      progress: {
        page: 0,
        finished: false,
        status: 'in_progress',
        status_changed_at: null,
        last_read_at: '2026-01-01T00:00:00Z',
      },
    }),
  ])
  renderApp('/libraries/1')

  // Read before and being read again, which its first page is too.
  expect(await link(/Comic 5/)).toHaveAccessibleName(/Page 1 of 20/)
  expect(await link(/Comic 1/)).toHaveAccessibleName(/Missing: its file is gone/)
  expect(await link(/Comic 2/)).toHaveAccessibleName(/Unreadable: it can’t be opened/)
  expect(await link(/Comic 3/)).toHaveAccessibleName(/Page 5 of 20/)
  expect(await link(/Comic 4/)).toHaveAccessibleName(/Read$/)
  await expectNoViolations()
})

test('comics are named by what is known of them', async () => {
  shelf(
    [
      comic({ id: 1, title: null, series: 'Saga', number: '5' }),
      comic({ id: 2, title: 'Night', series: 'Saga', volume: '2', number: '6' }),
      comic({ id: 3, title: null }),
    ],
    {},
  )
  renderApp('/libraries/1')

  expect(await link('Saga #5 Unread')).toBeInTheDocument()
  expect(await link('Night Saga Vol. 2 #6 Unread')).toBeInTheDocument()
  expect(await link('comic-3.cbz Unread')).toBeInTheDocument()
})

test('manga is named by volume and chapter', async () => {
  shelf([comic({ id: 1, title: null, series: '漫画', volume: '3', number: '12' })], {
    type: 'manga',
  })
  renderApp('/libraries/1')

  expect(await link('漫画 Vol. 3 Ch. 12 Unread')).toBeInTheDocument()
})

test.each(['', '&view=list'])(
  'a series with no comics is not said to be an empty library (%s)',
  async (view) => {
    shelf([comic({ id: 1, series: 'Saga' })]).comics = []
    renderApp(`/libraries/1?series=Gone${view}`)

    await screen.findByText('This library has no comics in this series.')
    expect(screen.queryByText('This library has no comics yet.')).toBeNull()
    expect(screen.getByRole('link', { name: 'All series' })).toBeInTheDocument()
  },
)

test('comics of no series, where there are none, are not called a series', async () => {
  shelf([comic({ id: 1, series: 'Saga' })]).comics = []
  renderApp('/libraries/1?series=')

  await screen.findByText('This library has no comics without a series.')
})

test('empty library and no search results have different messages', async () => {
  const server = shelf([])
  const { user } = renderApp('/libraries/1')
  await screen.findByText('This library has no comics yet.')
  await expectNoViolations()

  server.comics = many(2)
  await user.type(screen.getByRole('searchbox'), 'nothing{Enter}')
  await screen.findByText('No comics match.')
  expect(screen.queryByText('This library has no comics yet.')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Clear search and filter' }))

  await link(/Comic 1 Unread$/)
  expect(screen.getByRole('searchbox')).toHaveValue('')
  expect(screen.getByRole('searchbox')).toHaveFocus()
})

test('an offline library says so, and still shows its comics', async () => {
  shelf(many(3), { status: 'offline' })
  renderApp('/libraries/1')

  await link(/Comic 1 Unread$/)

  expect(screen.getByText(/This library is offline/)).toBeInTheDocument()
})

test('a library that is not there is a page not found', async () => {
  shelf()
  renderApp('/libraries/9')

  await heading('Page not found')
  await expectNoViolations()
})

test('a failure to list the comics is said', async () => {
  const server = shelf()
  server.on('GET', '/api/comics', () => json({ detail: 'Something broke.' }, 500))
  renderApp('/libraries/1')

  expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong')
})

test('a scan refreshes what is on screen, at most every 2 s, and moves nothing', async () => {
  const server = shelf(many(2000))
  renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  await waitFor(() => expect(FakeEventSource.open).toHaveLength(1))
  const source = FakeEventSource.open[0]!
  act(() => source.onopen?.())
  await act(() => new Promise((resolve) => setTimeout(resolve, 50)))
  await scrollWindow(20_000)
  const focused = await link(/Comic 370 Unread$/)
  act(() => focused.focus())
  await act(() => new Promise((resolve) => setTimeout(resolve, 50)))
  vi.useFakeTimers()
  const before = server.asked('/api/comics').length
  const progress = async (done: number, ms: number) => {
    await act(async () => {
      source.send('job', job({ done, total: 100 }))
      await vi.advanceTimersByTimeAsync(ms)
    })
    return server.asked('/api/comics').length - before
  }
  // Only the pages in view, the first and the one with the focused comic: not all ten.
  server.comics[369] = comic({ id: 370, title: 'Renamed' })

  expect(await progress(1, 100)).toBeLessThanOrEqual(3)
  const once = server.asked('/api/comics').length - before
  expect(once).toBeGreaterThan(0)
  expect(await progress(2, 500)).toBe(once)
  expect(await progress(3, 500)).toBe(once)
  expect(await progress(4, 1500)).toBe(once * 2)
  // Once for what came in between, and not for each.
  expect(await progress(4, 5000)).toBe(once * 2)

  expect(focused).toHaveFocus()
  expect(focused).toHaveTextContent('Renamed')
  expect(window.scrollY).toBe(20_000)
})

test('another library’s scan refreshes nothing', async () => {
  const server = shelf()
  renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  await waitFor(() => expect(FakeEventSource.open).toHaveLength(1))
  const source = FakeEventSource.open[0]!

  await act(async () => {
    source.send('job', job({ library_id: 2, done: 5, total: 10 }))
    await new Promise((resolve) => setTimeout(resolve, 50))
  })

  expect(server.asked('/api/comics')).toHaveLength(1)
})

test('the grid stays within the page at a phone’s width', async () => {
  shelf()
  renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)

  setGridWidth(358)

  expect(await grid()).toHaveAttribute('aria-colcount', '2')
  expect(within(await grid()).getAllByRole('gridcell').length).toBe(3)
})

// The first row of comics, after any row of headers.
const firstRow = () =>
  screen
    .getAllByRole('row')
    .find((row) => !row.querySelector('[role="columnheader"]'))!
    .getAttribute('aria-rowindex')

test.each(['', '?view=list', '?view=series'])(
  'reloading the list %s returns to the same place',
  async (view) => {
    shelf(many(150).map((c) => ({ ...c, series: `Series ${c.id}` })))
    const before = renderApp(`/libraries/1${view}`)
    await screen.findByRole('grid')
    await scrollWindow(4000)
    const row = firstRow()
    before.unmount()
    // As a reload: nothing is left in memory, the page starts at its top, the history stays.
    await scrollWindow(0)
    vi.resetModules()
    const reloaded = await import('./test/render')

    reloaded.renderApp(before.history)

    await screen.findByRole('grid')
    await waitFor(() => expect(window.scrollY).toBe(4000))
    expect(firstRow()).toBe(row)
  },
)

function withMissing() {
  const server = shelf([comic({ id: 1, file_status: 'missing' }), comic({ id: 2 })])
  server.on('GET', '/api/comics/1', () =>
    json(detail({ file_status: 'missing', fields: {}, relative_path: 'Gone.cbz' })),
  )
  server.on('GET', '/api/comics/2', () => json(detail({ id: 2 })))
  server.on('DELETE', '/api/comics/1', () => new Response(null, { status: 204 }))
  return server
}

const at = (history: ReturnType<typeof renderApp>['history']) =>
  history.location.state.__TSR_index

test('“Back to …” goes back, rather than adding a step', async () => {
  withMissing()
  const { user, history } = renderApp('/libraries/1?q=comic')
  await user.click(await link(/Comic 2/))
  await screen.findByRole('link', { name: 'Back to Shelf' })
  expect(at(history)).toBe(1)

  await user.click(screen.getByRole('link', { name: 'Back to Shelf' }))

  await heading('Shelf')
  expect(at(history)).toBe(0)
})

async function removeIt(user: ReturnType<typeof renderApp>['user']) {
  await user.click(await screen.findByRole('button', { name: 'Remove from Tankobox' }))
  await user.click(screen.getByRole('button', { name: 'Remove comic' }))
}

test('removing a comic opened from the library goes back to the list as it was', async () => {
  const server = withMissing()
  const { user, history } = renderApp('/libraries/1?q=comic&status=missing')
  await user.click(await link(/Comic 1/))

  await removeIt(user)

  await heading('Shelf')
  expect(at(history)).toBe(0)
  expect(history.location.search).toContain('status=missing')
  expect(server.sent('DELETE', '/api/comics/1')).toHaveLength(1)
})

test('removing a comic opened by its address leaves no way back to it', async () => {
  withMissing()
  const { user, history } = renderApp('/comics/1')

  await removeIt(user)

  await heading('Shelf')
  expect(history.location.pathname).toBe('/libraries/1')
  expect(at(history)).toBe(0)
})

test('a missing comic with no stored cover shows its title at once', async () => {
  shelf([comic({ id: 1, file_status: 'missing' })])
  renderApp('/libraries/1')
  const cell = await link(/Comic 1/)
  await waitFor(() => expect(cell.querySelector('img')).toHaveAttribute('src'))

  fireEvent.error(cell.querySelector('img')!)

  expect(cell.querySelector('img')).not.toBeInTheDocument()
  expect(within(cell).getByText('Missing: its file is gone')).toHaveClass('problem')
})

test('a page that could not be fetched can be tried again from where the person is', async () => {
  const server = shelf(many(1000))
  let fail = true
  const listed = (offset: number) => ({
    total: 1000,
    items: server.comics.slice(offset, offset + 200),
  })
  server.on('GET', '/api/comics', ({ url }) => {
    const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset'))
    return offset && fail ? json({ detail: 'Broken.' }, 500) : json(listed(offset))
  })
  const { user } = renderApp('/libraries/1')
  await link(/Comic 1 Unread$/)
  await scrollWindow(20_000)

  const again = await screen.findByRole('button', { name: 'Try again' })
  expect(screen.getAllByText('Not loaded').length).toBeGreaterThan(0)
  expect(screen.queryByText('Loading…')).not.toBeInTheDocument()
  // After the grid, so that it stays at the foot of the window while that is scrolled.
  expect(screen.getByRole('grid').compareDocumentPosition(again)).toBe(
    Node.DOCUMENT_POSITION_FOLLOWING,
  )
  fail = false
  await user.click(again)

  await waitFor(() => expect(screen.queryByText('Not loaded')).not.toBeInTheDocument())
  expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
})

test('a first page that could not be fetched can be tried again', async () => {
  const server = shelf()
  let fail = true
  server.on('GET', '/api/comics', () =>
    fail ? json({ detail: 'Broken.' }, 500) : json({ total: 3, items: server.comics }),
  )
  const { user } = renderApp('/libraries/1')
  const again = await screen.findByRole('button', { name: 'Try again' })

  fail = false
  await user.click(again)

  await link(/Comic 2/)
})

const read = {
  page: 19,
  finished: true,
  status: 'read' as const,
  status_changed_at: null,
  last_read_at: '2026-01-01T00:00:00Z',
}
const inSeries = () => [
  comic({ id: 1, series: 'Saga', number: '1', title: null, progress: read }),
  comic({ id: 2, series: 'Saga', number: '2', title: null }),
  comic({ id: 3, series: '1984', number: '1', title: null }),
  comic({ id: 4, series: null, title: 'Loose' }),
]

test('the series view has one cell for each series, with its counts', async () => {
  const server = shelf(inSeries())
  renderApp('/libraries/1?view=series')

  const saga = await link(/Saga/)
  expect(saga).toHaveAccessibleName('Saga 2 comics 1 unread')
  expect(await link(/No series/)).toHaveAccessibleName('No series 1 comic 1 unread')
  expect(screen.getByRole('grid', { name: 'Series' })).toBeInTheDocument()
  // It counts what is unread, and has no icon of its own.
  expect(document.querySelector('.badge')).not.toBeInTheDocument()
  expect(screen.getByText('3 series')).toBeInTheDocument()
  expect(server.asked('/api/series')[0]!.get('library')).toBe('1')
  // The series list has no order or filter of its own.
  expect(screen.queryByLabelText('Sort by')).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Show')).not.toBeInTheDocument()
  await expectNoViolations()
})

test('choosing a series shows its comics, with a way back', async () => {
  const server = shelf(inSeries())
  const { user, history } = renderApp('/libraries/1?view=series')

  await user.click(await link(/Saga/))

  await heading('Saga')
  await link('Saga #2 Unread')
  expect(screen.queryByRole('link', { name: /Loose/ })).not.toBeInTheDocument()
  expect(server.asked('/api/comics').at(-1)!.get('series')).toBe('Saga')
  expect(history.location.search).toContain('series=Saga')
  await expectNoViolations()
  await user.click(screen.getByRole('link', { name: 'All series' }))
  await heading('Shelf')
  await link(/No series/)

  // And the browser's own way back.
  await user.click(await link(/Saga/))
  await heading('Saga')
  act(() => history.back())
  await heading('Shelf')
})

test.each([
  ['1984', /1984/, '1984'],
  ['', /No series/, 'No series'],
])('the series %j can be chosen and opened by its address', async (series, name, title) => {
  const server = shelf(inSeries())
  const first = renderApp('/libraries/1?view=series')
  await first.user.click(await link(name))
  await heading(title)
  expect(server.asked('/api/comics').at(-1)!.get('series')).toBe(series)
  const address = first.history.location.href
  first.unmount()

  renderApp(address)

  await heading(title)
  expect(server.asked('/api/comics').at(-1)!.get('series')).toBe(series)
})

test('the view is chosen from the page and kept in the URL', async () => {
  shelf(inSeries())
  const { user, history } = renderApp('/libraries/1')
  await link('Loose Unread')
  const view = screen.getByLabelText('View')

  await user.selectOptions(view, 'List')

  await screen.findByRole('grid', { name: 'Comics' })
  expect(history.location.search).toContain('view=list')
  expect(document.querySelector('img')).not.toBeInTheDocument()
  await user.selectOptions(view, 'Series')
  await screen.findByRole('grid', { name: 'Series' })
  await user.selectOptions(view, 'Covers')
  await link('Loose Unread')
  expect(history.location.search).not.toContain('view')
})

test.each([
  ['list', '/api/comics'],
  ['series', '/api/series'],
])('the %s view can be tried again too', async (view, path) => {
  const server = shelf(inSeries())
  server.on('GET', path, () => json({ detail: 'Broken.' }, 500))
  renderApp(`/libraries/1?view=${view}`)

  expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument()
})

test('“All series” is big enough to touch', async () => {
  shelf(inSeries())
  renderApp('/libraries/1?view=series&series=Saga')

  expect(await screen.findByRole('link', { name: 'All series' })).toHaveClass('tap')
})

const atPage = (page: number, status: 'read' | 'in_progress') => ({
  page,
  finished: status === 'read',
  status,
  status_changed_at: null,
  last_read_at: '2026-01-01T00:00:00Z',
})

/** The icon in the corner of a comic's cover, and what its cell says in words under it. */
async function badged(changes: Parameters<typeof comic>[0]) {
  shelf([comic({ id: 1, ...changes })])
  renderApp('/libraries/1')
  const cell = await link(/Comic 1/)
  return {
    cell,
    badge: cell.querySelector<HTMLElement>('.badge')!,
    under: [...cell.querySelectorAll('.cell-status')].map((line) => line.textContent),
  }
}

test('an unread comic has its icon, which says so', async () => {
  const { cell, badge, under } = await badged({})

  expect(badge).toHaveAttribute('data-status', 'unread')
  expect(badge).toHaveAttribute('title', 'Unread')
  expect(badge).toHaveTextContent('Unread')
  expect(cell).toHaveAccessibleName('Comic 1 Unread')
  expect(under).toEqual([])
  await expectNoViolations()
})

test.each([
  [1, 'Read once'],
  [3, 'Read 3 times'],
  [120, 'Read 120 times'],
])('a comic read %i times has a tick and the number, and no word under it', async (count, words) => {
  const { cell, badge, under } = await badged({
    read_count: count,
    progress: atPage(19, 'read'),
  })

  expect(badge).toHaveAttribute('data-status', 'read')
  expect(badge).toHaveAttribute('title', words)
  expect(badge.querySelector('[aria-hidden="true"]:not(svg)')).toHaveTextContent(String(count))
  expect(cell).toHaveAccessibleName(`Comic 1 ${words}`)
  expect(under).toEqual([])
})

test.each([
  [4, 0.25],
  [0, 0.1],
  [19, 0.9],
])('a comic at page %i has a ring filled to %f, and keeps its page under it', async (page, part) => {
  const { cell, badge, under } = await badged({
    read_count: 2,
    progress: atPage(page, 'in_progress'),
  })

  expect(badge).toHaveAttribute('data-status', 'in_progress')
  expect(badge.querySelector('.arc')).toHaveAttribute('stroke-dasharray', `${part * 100} 100`)
  // Read before, and being read again: no number.
  expect(badge).toHaveTextContent(/^$/)
  expect(badge).toHaveAttribute('title', `Page ${page + 1} of 20`)
  expect(under).toEqual([`Page ${page + 1} of 20`])
  // Heard once.
  expect(cell).toHaveAccessibleName(`Comic 1 Page ${page + 1} of 20`)
})

test('a missing comic keeps its words, and says how far it was read', async () => {
  const { cell, under } = await badged({
    file_status: 'missing',
    progress: atPage(4, 'in_progress'),
  })

  expect(under).toEqual(['Missing: its file is gone'])
  expect(cell).toHaveAccessibleName('Comic 1 Missing: its file is gone Page 5 of 20')
})
