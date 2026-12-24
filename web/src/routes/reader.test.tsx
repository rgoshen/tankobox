import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, onTestFinished, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { onScreen, showing, stage, swipe, tap, where, withPages } from '../test/reader'
import { setGridWidth } from '../test/layout'
import { picture } from '../test/pages'
import { renderApp } from '../test/render'
import { json, type Server } from '../test/server'
import { SMALL } from './reader'
import { statusOf } from '../reader/resume'

async function open(options: Parameters<typeof withPages>[0] = {}, at = '/comics/1/read') {
  const tankobox = withPages(options)
  const app = renderApp(at)
  await waitFor(() => expect(onScreen().length).toBeGreaterThan(0))
  return { ...tankobox, ...app }
}

const button = (name: string) => screen.getByRole('button', { name })

type User = Awaited<ReturnType<typeof open>>['user']
async function press(user: User, name: 'First' | 'Previous' | 'Next' | 'Last', times = 1) {
  while (times--) await user.click(button(`${name} page`))
}

test('the first page is shown alone, without the header of the app', async () => {
  await open()

  expect(onScreen()).toEqual(['Page 1'])
  expect(where()).toBe('Page 1 of 24')
  expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Saga 005.cbz')
  await expectNoViolations()
})

test('the next two spreads are preloaded, and the one before kept', async () => {
  const { user, asked } = await open()
  await waitFor(() => expect(asked()).toEqual([0, 1, 2]))

  await press(user, 'Next')
  await waitFor(() => expect(asked()).toEqual([0, 1, 2, 3]))

  await press(user, 'Last')
  await waitFor(() => expect(asked()).toEqual([0, 1, 2, 3, 23, 22]))
})

test('each page is asked for by its fingerprint, at a width that covers it', async () => {
  const { server } = await open()

  const url = server.requests.find((r) => r.url.startsWith('/api/comics/1/pages/0'))!.url

  expect(url).toBe('/api/comics/1/pages/0?width=800&v=f1')
})

test('changing single or double keeps the current page', async () => {
  const { user } = await open({ wide: [7] })
  await press(user, 'Next', 3)
  await showing('Page 4 of 24')

  await user.click(button('Two pages'))
  await showing('Pages 4 and 5 of 24')
  await waitFor(() => expect(onScreen()).toEqual(['Page 4', 'Page 5']))
  await press(user, 'Next')
  await showing('Pages 6 and 7 of 24')
  await press(user, 'Next')
  await showing('Page 8 of 24')
  await press(user, 'Previous')
  await showing('Pages 6 and 7 of 24')

  await user.click(button('Two pages'))
  await showing('Page 6 of 24')
})

test('a pair is drawn from the right in right-to-left mode, and direction can be switched', async () => {
  const { user } = await open({ type: 'manga' })
  await user.click(button('Two pages'))
  await press(user, 'Next')

  await waitFor(() => expect(onScreen()).toEqual(['Page 3', 'Page 2']))
  await user.click(button('Right to left'))

  await waitFor(() => expect(onScreen()).toEqual(['Page 2', 'Page 3']))
  expect(button('Right to left')).toHaveAttribute('aria-pressed', 'false')
})

test('page changes are announced as "Page 5 of 24"', async () => {
  const { user } = await open({ comic: { progress: progress(3) } })
  expect(screen.getByTestId('where')).toHaveAttribute('role', 'status')

  await press(user, 'Next')

  await showing('Page 5 of 24')
})

test('a page is shown before the sizes of the others have come', async () => {
  const tankobox = withPages({ comic: { progress: progress(4) } })
  tankobox.server.on('GET', '/api/comics/1/pages', () => new Promise<Response>(() => {}))
  renderApp('/comics/1/read')

  await waitFor(() => expect(onScreen()).toEqual(['Page 5']))
})

test('a page error shows the placeholder and reading continues', async () => {
  const tankobox = withPages()
  tankobox.server.on('GET', '/api/comics/1/pages/1', () => picture({ 'X-Page-Error': '1' }))
  let failing = true
  tankobox.server.on('GET', '/api/comics/1/pages/2', () =>
    failing
      ? json({ detail: "This comic's file can't be opened.", code: 'file_unavailable' }, 503)
      : picture(),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await press(user, 'Next')
  await waitFor(() => expect(onScreen()).toEqual(['Page 2 can’t be shown']))

  await press(user, 'Next')
  expect(await screen.findByRole('alert')).toHaveTextContent('Page 3')
  expect(screen.getByRole('alert')).toHaveTextContent('This comic’s file can’t be opened.')
  expect(where()).toBe('Page 3 of 24')

  failing = false
  await user.click(button('Try again'))
  await waitFor(() => expect(onScreen()).toEqual(['Page 3']))

  await press(user, 'Next')
  await showing('Page 4 of 24')
})

test('a comic that cannot be read says so', async () => {
  for (const comic of [
    { file_status: 'missing' as const },
    { file_status: 'unreadable' as const },
    { fingerprint: null },
    { page_count: null },
    { page_count: 0 },
  ]) {
    withPages({ comic })
    const view = renderApp('/comics/1/read')

    expect(await screen.findByText('This comic can’t be opened for reading.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Close' })).toHaveAttribute('href', '/comics/1')
    view.unmount()
  }
})

test('every turn has a button, which stands on the side it turns to', async () => {
  const manga = await open({ type: 'manga' })
  const names = () =>
    [...document.querySelectorAll('.turns button')].map((b) => b.getAttribute('aria-label'))
  expect(names()).toEqual(['Last page', 'Next page', 'Previous page', 'First page'])

  await press(manga.user, 'Last')
  await showing('Page 24 of 24')
  await press(manga.user, 'First')
  await showing('Page 1 of 24')
  manga.unmount()

  await open()
  expect(names()).toEqual(['First page', 'Previous page', 'Next page', 'Last page'])
})

test('Close goes back to where the person was, or else to the comic', async () => {
  const { user, history } = await open()

  await user.click(screen.getByRole('link', { name: 'Close' }))

  await waitFor(() => expect(history.location.pathname).toBe('/comics/1'))
  expect(history.location.state.__TSR_index).toBe(0)
})

test('on a small window the rest of the controls are behind a View button', async () => {
  smallWindow()
  const { user } = await open()
  const bottom = () => document.querySelector('.reader-bar.bottom')!
  const view = button('View')
  expect(view).toHaveAttribute('aria-expanded', 'false')
  expect(bottom()).not.toHaveAttribute('data-open')
  // These are the ones the stylesheet keeps out of the one row.
  for (const name of ['First page', 'Last page']) expect(button(name)).toHaveClass('extra')
  expect(button('Two pages').closest('.more')).not.toBeNull()
  for (const name of ['Previous page', 'Next page']) expect(button(name)).not.toHaveClass('extra')

  await user.click(view)

  expect(view).toHaveAttribute('aria-expanded', 'true')
  expect(bottom()).toHaveAttribute('data-open')
  await expectNoViolations()
})

test('a list of page sizes from another file is not used', async () => {
  const tankobox = withPages()
  tankobox.server.on('GET', '/api/comics/1/pages', () =>
    json(
      Array.from({ length: 24 }, (_, index) => ({ index, width: 1600, height: 1200 })),
      200,
      { ETag: '"f2-pages"' },
    ),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await user.click(button('Two pages'))
  await press(user, 'Next')

  // All of them wide would keep every page alone.
  await showing('Page 2 of 24')
})

test.each([
  ['comics', 0],
  ['manga', 500],
] as const)('a new page starts at its top, on the side it is read from (%s)', async (type, left) => {
  const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollTo')
  vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(500)
  const { user } = await open({ type })
  scrolled.mockClear()

  await press(user, 'Next')

  await waitFor(() => expect(scrolled).toHaveBeenLastCalledWith(left, 0))
  expect(scrolled.mock.contexts.at(-1)).toBe(stage())
})

test('a page that failed while fetched ahead is asked for again on a turn', async () => {
  const tankobox = withPages()
  let tries = 0
  tankobox.server.on('GET', '/api/comics/1/pages/2', () =>
    ++tries === 1 ? json({ detail: 'Busy.', code: 'file_unavailable' }, 503) : picture(),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(tries).toBe(1))

  await press(user, 'Next')
  await waitFor(() => expect(tries).toBe(2))
  await press(user, 'Next')

  await waitFor(() => expect(onScreen()).toEqual(['Page 3']))
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('left arrow goes forward in right-to-left mode and back in left-to-right', async () => {
  const rtl = await open({ type: 'manga' })
  await rtl.user.keyboard('{ArrowLeft}{ArrowLeft}')
  await showing('Page 3 of 24')
  await rtl.user.keyboard('{ArrowRight}')
  await showing('Page 2 of 24')
  rtl.unmount()

  const ltr = await open()
  await ltr.user.keyboard('{ArrowRight}{ArrowRight}')
  await showing('Page 3 of 24')
  await ltr.user.keyboard('{ArrowLeft}')
  await showing('Page 2 of 24')
})

test('space, Page Down, Page Up, Home and End work', async () => {
  const { user } = await open()

  await user.keyboard(' ')
  await showing('Page 2 of 24')
  await user.keyboard('{PageDown}')
  await showing('Page 3 of 24')
  await user.keyboard('{Shift>} {/Shift}')
  await showing('Page 2 of 24')
  await user.keyboard('{End}')
  await showing('Page 24 of 24')
  await user.keyboard('{PageUp}')
  await showing('Page 23 of 24')
  await user.keyboard('{Home}')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowLeft}')
  await showing('Page 1 of 24')
})

test('keys with Ctrl, Cmd or Alt, and in a form control, are left to the browser', async () => {
  const { user } = await open()
  const field = document.body.appendChild(document.createElement('input'))

  await user.keyboard('{Control>}{ArrowRight}{/Control}{Alt>}{ArrowRight}{/Alt}')
  await user.keyboard('{Meta>}{End}{/Meta}')
  field.focus()
  await user.keyboard('{ArrowRight}{End} ')

  expect(where()).toBe('Page 1 of 24')
  field.remove()
})

test('a focused button keeps Space and Enter to itself, and lets the arrows turn', async () => {
  const { user } = await open()

  button('Next page').focus()
  await user.keyboard(' ')
  await showing('Page 2 of 24')
  await user.keyboard('{Enter}')
  await showing('Page 3 of 24')
  await user.keyboard('{ArrowRight}')
  await showing('Page 4 of 24')
})

test('clicking or swiping either side turns the page', async () => {
  await open()

  tap(0.9)
  await showing('Page 2 of 24')
  tap(0.1)
  await showing('Page 1 of 24')
  swipe(0.7, 0.3)
  await showing('Page 2 of 24')
  swipe(0.3, 0.7)
  await showing('Page 1 of 24')
  // Mostly downwards is scrolling, not a turn.
  swipe(0.7, 0.5, 400)
  expect(where()).toBe('Page 1 of 24')
})

test('right to left turns the other way by click and swipe', async () => {
  await open({ type: 'manga' })

  tap(0.1)
  await showing('Page 2 of 24')
  swipe(0.3, 0.7)
  await showing('Page 3 of 24')
  tap(0.9)
  await showing('Page 2 of 24')
})

test('a drag is not a click', async () => {
  await open()
  const point = (clientX: number) => ({ pointerId: 1, isPrimary: true, clientX, clientY: 300 })

  fireEvent.pointerDown(stage(), point(900))
  fireEvent.pointerMove(stage(), point(960))
  fireEvent.pointerUp(stage(), point(960))
  fireEvent.click(stage(), point(960))

  expect(where()).toBe('Page 1 of 24')
})

test('Escape goes back as Close does', async () => {
  const direct = await open()
  await direct.user.keyboard('{Escape}')
  await waitFor(() => expect(direct.history.location.pathname).toBe('/comics/1'))
  expect(direct.history.location.state.__TSR_index).toBe(0)
})

const finger = (pointerId: number, share: number, isPrimary = true) => ({
  pointerId,
  isPrimary,
  pointerType: 'touch',
  clientX: window.innerWidth * share,
  clientY: 300,
})

test('two fingers pinch, and neither swipes nor taps', async () => {
  await open()

  fireEvent.pointerDown(stage(), finger(1, 0.7))
  fireEvent.pointerDown(stage(), finger(2, 0.8, false))
  fireEvent.pointerUp(stage(), finger(1, 0.3))
  fireEvent.click(stage(), finger(1, 0.9))

  expect(where()).toBe('Page 1 of 24')
})

test('a finger the browser takes to scroll with taps nothing', async () => {
  await open()

  fireEvent.pointerDown(stage(), finger(1, 0.9))
  fireEvent.pointerCancel(stage(), finger(1, 0.9))
  fireEvent.click(stage(), finger(1, 0.9))

  expect(where()).toBe('Page 1 of 24')
})

test('zoomed in by a pinch, a tap goes by the side of what is seen', async () => {
  const seen = Object.assign(new EventTarget(), { scale: 2, offsetLeft: 512, width: 512 })
  vi.stubGlobal('visualViewport', seen)
  await open({ comic: { progress: progress(4) } })

  // In the right half of the page, and on the left of the screen.
  tap(0.55)

  await showing('Page 4 of 24')
})

function progress(page: number, finished = false) {
  const status = statusOf(page, finished)
  return { page, finished, status, status_changed_at: null, last_read_at: '2026-05-01T00:00:00Z' }
}

const PROGRESS = '/api/comics/1/progress'

interface Sent {
  page: number
  finished?: boolean
  reader: string
  sequence: number
  v: string
}

const saves = (server: Server) => server.sent('PUT', PROGRESS).map((r) => r.body as Sent)
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

test('position is saved within 1 s and when leaving', async () => {
  const { user, server } = await open()

  await user.keyboard('{ArrowRight}')

  await waitFor(() => expect(saves(server)).toHaveLength(1), { timeout: 1000 })
  expect(saves(server)[0]).toMatchObject({ page: 1, sequence: 1, v: 'f1' })
  expect(saves(server)[0]!.finished).toBeUndefined()
  expect(saves(server)[0]!.reader).toMatch(/^\w{8,64}$/)
  expect(server.sent('PUT', PROGRESS)[0]!.keepalive).toBe(true)

  await user.keyboard('{ArrowRight}{Escape}')

  expect(saves(server)).toHaveLength(2)
  expect(saves(server)[1]).toMatchObject({ page: 2, sequence: 2, reader: saves(server)[0]!.reader })
})

test.each(['pagehide', 'visibilitychange'])('position is saved at once on %s', async (event) => {
  const { user, server } = await open()
  await user.keyboard('{ArrowRight}')
  if (event === 'visibilitychange') {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true })
    fireEvent(document, new Event(event))
  } else fireEvent(window, new Event(event))

  expect(saves(server)).toMatchObject([{ page: 1 }])
  expect(server.sent('PUT', PROGRESS)[0]!.keepalive).toBe(true)
})

test('quick turns are saved once, as the last of them', async () => {
  const { user, server } = await open()

  await user.keyboard('{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}')
  await pause(700)

  expect(saves(server)).toMatchObject([{ page: 4 }])
})

test('opening alone saves nothing, however it is left', async () => {
  for (const progress_ of [null, progress(23, true), progress(6)]) {
    const view = await open({ comic: { progress: progress_ } })
    fireEvent(window, new Event('pagehide'))
    await view.user.keyboard('{Escape}')
    await pause(600)
    expect(saves(view.server)).toEqual([])
    view.unmount()
  }
})

test('reopens where you stopped', async () => {
  await open({ comic: { progress: progress(6) } })
  expect(where()).toBe('Page 7 of 24')
})

test('a finished comic is read again from the first page, and stays finished', async () => {
  const { user, server, state } = await open({ comic: { progress: progress(23, true) } })
  expect(where()).toBe('Page 1 of 24')

  await user.keyboard('{ArrowRight}{Escape}')

  await waitFor(() => expect(state.comic.progress).toMatchObject({ page: 1, finished: true }))
  expect(saves(server)).toHaveLength(1)
})

test('a reload stays on the page it was on, though the server has not heard yet', async () => {
  const first = await open({ comic: { progress: progress(23, true) } })
  await first.user.keyboard('{ArrowRight}{ArrowRight}')
  await showing('Page 3 of 24')
  first.unmount()

  withPages({ comic: { progress: progress(23, true) } })
  renderApp(first.history)

  await showing('Page 3 of 24')
})

test('reaching the last spread finishes the comic, though its first page is not the last', async () => {
  const { user, server } = await open({ comic: { page_count: 23 } })
  await user.click(button('Two pages'))
  await user.keyboard('{ArrowRight}')
  await showing('Pages 2 and 3 of 23')

  await user.keyboard('{End}{Escape}')

  // Pages 22 and 23 are the last spread, and it is the last page that is kept.
  await waitFor(() => expect(saves(server)).toMatchObject([{ page: 22, finished: true }]))
})

test('finished is still said if the person turns back before it was sent', async () => {
  const { user, server } = await open()

  await user.keyboard('{End}{ArrowLeft}{Escape}')

  expect(saves(server)).toMatchObject([{ page: 22, finished: true }])
})

test('going on past the last page finishes a comic opened at its end', async () => {
  const { user, server } = await open({ comic: { page_count: 1 } })

  await user.keyboard('{ArrowRight}{Escape}')

  expect(saves(server)).toMatchObject([{ page: 0, finished: true }])
})

test('the end of the comic is said', async () => {
  const { user } = await open({ comic: { progress: progress(23) } })

  await user.keyboard(' ')

  await showing('Page 24 of 24. End of comic.')
})

test('a place that cannot be saved is said quietly, and reading goes on', async () => {
  const tankobox = withPages()
  let failing = true
  tankobox.server.on('PUT', PROGRESS, () =>
    failing ? json({ detail: 'Broken.' }, 500) : json(progress(2)),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await user.keyboard('{ArrowRight}')

  expect(await screen.findByText('Your place couldn’t be saved.')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  failing = false
  await user.keyboard('{ArrowRight}')
  await showing('Page 3 of 24')
  await waitFor(() =>
    expect(screen.queryByText('Your place couldn’t be saved.')).not.toBeInTheDocument(),
  )
})

test('a place that a full disk turns away is said to be for that reason', async () => {
  const tankobox = withPages()
  let full = true
  tankobox.server.on('PUT', PROGRESS, () =>
    full ? json({ detail: 'Full.', code: 'disk_full' }, 507) : json(progress(2)),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await user.keyboard('{ArrowRight}')

  const why = 'The disk holding Tankobox’s settings is full.'
  expect(await screen.findByText(`Your place couldn’t be saved. ${why}`)).toBeInTheDocument()
  full = false
  await user.keyboard('{ArrowRight}')
  await waitFor(() => expect(screen.queryByText(new RegExp(why))).not.toBeInTheDocument())
})

test('a busy database is tried again, with only the newest place', async () => {
  const tankobox = withPages()
  let busy = true
  tankobox.server.on('PUT', PROGRESS, () =>
    busy
      ? json({ detail: 'Busy.', code: 'database_busy' }, 503, { 'Retry-After': '1' })
      : json(progress(2)),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await user.keyboard('{ArrowRight}')
  await waitFor(() => expect(saves(tankobox.server)).toHaveLength(1))
  await user.keyboard('{ArrowRight}')
  await waitFor(() => expect(saves(tankobox.server)).toHaveLength(2))
  busy = false
  await pause(1500)

  expect(saves(tankobox.server).map((s) => s.page)).toEqual([1, 2, 2])
})

test('after reading, the comic page and the library show how far', async () => {
  const tankobox = withPages()
  const { user, queryClient, history } = renderApp('/comics/1')
  queryClient.setQueryData(['browse', 1, 'comics'], { total: 0, items: [] })
  await user.click(await screen.findByRole('link', { name: 'Read' }))
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await user.keyboard('{ArrowRight}')
  await showing('Page 2 of 24')
  await user.keyboard('{Escape}')

  expect(await screen.findByRole('link', { name: 'Continue on page 2' })).toBeInTheDocument()
  expect(screen.getByTestId('progress')).toHaveTextContent('Page 2 of 24')
  expect(history.location.pathname).toBe('/comics/1')
  expect(history.location.state.__TSR_index).toBe(0)
  await waitFor(() =>
    expect(queryClient.getQueryState(['browse', 1, 'comics'])?.isInvalidated).toBe(true),
  )
  expect(saves(tankobox.server)).toHaveLength(1)
})

test('storage that is blocked or holds something else breaks nothing', async () => {
  sessionStorage.setItem('tankobox.reading', '[["", "seven"], 3]')
  localStorage.setItem('tankobox.reader.comics', '{')
  const view = await open()
  await view.user.keyboard('{ArrowRight}')
  await showing('Page 2 of 24')
  view.unmount()

  const refuse = () => {
    throw new DOMException('denied', 'SecurityError')
  }
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse)
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse)
  const blocked = await open()
  await blocked.user.keyboard('{ArrowRight}')
  await showing('Page 2 of 24')
  vi.restoreAllMocks()
})

/** The drawn size of the first picture on screen, in pixels. */
const drawn = () => {
  const image = document.querySelector<HTMLImageElement>('.spread img')!
  return [parseInt(image.style.width), parseInt(image.style.height)]
}

async function zoomTo(user: Awaited<ReturnType<typeof open>>['user'], percent: number) {
  const level = () => Number(screen.getByTestId('zoom').textContent.replace('%', ''))
  while (level() < percent) await user.click(button('Zoom in'))
  while (level() > percent) await user.click(button('Zoom out'))
}

test('the page can fit the window, its width or its height, or be zoomed from 50% to 400%', async () => {
  const { user } = await open()
  // The window is 1024 by 768, and the page two wide to three high.
  expect(drawn()).toEqual([512, 768])
  expect(button('Fit page')).toHaveAttribute('aria-pressed', 'true')

  await user.click(button('Fit width'))
  expect(drawn()).toEqual([1024, 1536])
  await user.click(button('Fit height'))
  expect(drawn()).toEqual([512, 768])

  await zoomTo(user, 50)
  expect(drawn()).toEqual([256, 384])
  expect(button('Zoom out')).toHaveAttribute('aria-disabled', 'true')
  await zoomTo(user, 400)
  expect(drawn()).toEqual([2048, 3072])
  expect(button('Zoom in')).toHaveAttribute('aria-disabled', 'true')
  await user.click(button('Fit page'))
  expect(drawn()).toEqual([512, 768])
})

test('a sharper screen is asked for more pixels for the same size', async () => {
  vi.stubGlobal('devicePixelRatio', 2)

  const { server } = await open()

  expect(server.requests.some((r) => r.url.includes('/pages/0?width=1200'))).toBe(true)
  expect(server.requests.some((r) => r.url.includes('/pages/0?width=800'))).toBe(false)
})

test('zooming in asks for a larger picture, and keeps the old one until it has come', async () => {
  const { user, server } = await open()
  const widths = () =>
    server.requests
      .filter((r) => r.url.startsWith('/api/comics/1/pages/0?'))
      .map((r) => new URLSearchParams(r.url.split('?')[1]).get('width'))
  const before = document.querySelector('.spread img')
  server.on('GET', '/api/comics/1/pages/0', () => new Promise<Response>(() => {}))

  await zoomTo(user, 200)

  expect(widths()).toEqual(['800', '1200'])
  expect(document.querySelector('.spread img')).toBe(before)
  expect(drawn()).toEqual([1024, 1536])

  // A smaller size asks for nothing: what is held covers it.
  await zoomTo(user, 100)
  expect(widths()).toEqual(['800', '1200'])
})

test('a page wider than the window is panned by the arrows, which then turn nothing', async () => {
  const { user } = await open()
  const scrollBy = vi.spyOn(HTMLElement.prototype, 'scrollBy')
  await zoomTo(user, 300)

  await user.keyboard('{ArrowRight}{ArrowLeft}{ArrowDown}{ArrowUp}')

  expect(scrollBy.mock.calls.map((call) => call[0])).toEqual([
    { left: 102, top: 0 },
    { left: -102, top: 0 },
    { left: 0, top: 77 },
    { left: 0, top: -77 },
  ])
  expect(where()).toBe('Page 1 of 24')
  await user.keyboard('{PageDown}')
  await showing('Page 2 of 24')
  scrollBy.mockRestore()
})

test('Space reads down a page taller than the window before it turns', async () => {
  const { user } = await open()
  await user.click(button('Fit width'))
  const scrollBy = vi.spyOn(HTMLElement.prototype, 'scrollBy')
  let top = 0
  Object.defineProperties(stage(), {
    scrollHeight: { get: () => 1536 },
    clientHeight: { get: () => 768 },
    scrollTop: { get: () => top },
  })
  stage().focus()

  await user.keyboard(' ')
  expect(scrollBy).toHaveBeenLastCalledWith({ left: 0, top: 691 })
  top = 768
  await user.keyboard(' ')
  await showing('Page 2 of 24')
  top = 300
  await user.keyboard('{PageUp}')
  expect(scrollBy).toHaveBeenLastCalledWith({ left: 0, top: -691 })
  expect(where()).toBe('Page 2 of 24')
  scrollBy.mockRestore()
})

test('a finger or mouse moves a page wider than the window, and turns nothing by it', async () => {
  const { user } = await open()
  await zoomTo(user, 300)
  const scrollBy = vi.spyOn(HTMLElement.prototype, 'scrollBy')

  swipe(0.7, 0.3)
  const point = (clientX: number, buttons: number) => ({
    pointerId: 1,
    isPrimary: true,
    pointerType: 'mouse',
    clientX,
    clientY: 300,
    buttons,
  })
  fireEvent.pointerDown(stage(), point(900, 1))
  fireEvent.pointerMove(stage(), point(860, 1))
  fireEvent.pointerMove(stage(), point(850, 1))
  fireEvent.pointerUp(stage(), point(850, 0))
  fireEvent.click(stage(), point(850, 0))
  fireEvent.pointerMove(stage(), point(700, 0))

  expect(scrollBy.mock.calls).toEqual([
    [40, 0],
    [10, 0],
  ])
  expect(where()).toBe('Page 1 of 24')
  // The browser moves the page under a finger.
  expect(stage()).toHaveAttribute('data-touch', 'pan')
  scrollBy.mockRestore()
})

test('a page zoomed with the browser’s own pinch is left to the browser', async () => {
  const viewport = Object.assign(new EventTarget(), { scale: 1 })
  vi.stubGlobal('visualViewport', viewport)
  await open()
  expect(stage()).toHaveAttribute('data-touch', 'turn')

  viewport.scale = 2
  act(() => void viewport.dispatchEvent(new Event('resize')))

  expect(stage()).toHaveAttribute('data-touch', 'browser')
  swipe(0.7, 0.3)
  expect(where()).toBe('Page 1 of 24')
})

test('how pages are shown is remembered for each type of library', async () => {
  const first = await open()
  await first.user.click(button('Two pages'))
  await first.user.click(button('Fit width'))
  first.unmount()

  const again = await open()
  expect(button('Two pages')).toHaveAttribute('aria-pressed', 'true')
  expect(button('Fit width')).toHaveAttribute('aria-pressed', 'true')
  again.unmount()

  await open({ type: 'manga' })
  expect(button('Two pages')).toHaveAttribute('aria-pressed', 'false')
  expect(button('Fit page')).toHaveAttribute('aria-pressed', 'true')
})

test('a switched direction is remembered for that comic alone', async () => {
  const first = await open({ type: 'manga' })
  await first.user.click(button('Right to left'))
  first.unmount()

  const again = await open({ type: 'manga' })
  expect(button('Right to left')).toHaveAttribute('aria-pressed', 'false')
  await again.user.click(button('Right to left'))
  again.unmount()
  expect(localStorage.getItem('tankobox.directions')).toBe('[]')

  localStorage.setItem('tankobox.directions', '[["2","ltr"]]')
  await open({ type: 'manga' })
  expect(button('Right to left')).toHaveAttribute('aria-pressed', 'true')
})

/** A browser that can fill the screen with the page. */
function withFullscreen() {
  let element: Element | null = null
  const set = (next: Element | null) => {
    element = next
    act(() => void document.dispatchEvent(new Event('fullscreenchange')))
    return Promise.resolve()
  }
  const request = vi.fn(() => set(document.documentElement))
  const exit = vi.fn(() => set(null))
  const properties = {
    fullscreenEnabled: { configurable: true, get: () => true },
    fullscreenElement: { configurable: true, get: () => element },
    exitFullscreen: { configurable: true, value: exit },
  }
  Object.defineProperties(document, properties)
  document.documentElement.requestFullscreen = request
  onTestFinished(() => {
    for (const name of Object.keys(properties)) Reflect.deleteProperty(document, name)
    Reflect.deleteProperty(document.documentElement, 'requestFullscreen')
  })
  return { request, exit, browserLeaves: () => set(null) }
}

test('F fills the screen, and Escape leaves that before it leaves the reader', async () => {
  const screens = withFullscreen()
  const { user, history } = await open()

  await user.keyboard('f')
  expect(screens.request).toHaveBeenCalled()
  expect(button('Full screen')).toHaveAttribute('aria-pressed', 'true')
  await user.keyboard('{Escape}')
  expect(screens.exit).toHaveBeenCalled()
  expect(history.location.pathname).toBe('/comics/1/read')

  // Some browsers leave full screen themselves and then pass the key on.
  await user.click(button('Full screen'))
  await screens.browserLeaves()
  await user.keyboard('{Escape}')
  expect(history.location.pathname).toBe('/comics/1/read')

  await pause(600)
  await user.keyboard('{Escape}')
  await waitFor(() => expect(history.location.pathname).toBe('/comics/1'))
})

test('closing the reader leaves full screen', async () => {
  const screens = withFullscreen()
  const { user } = await open()

  await user.click(button('Full screen'))
  await user.click(screen.getByRole('link', { name: 'Close' }))

  await waitFor(() => expect(screens.exit).toHaveBeenCalled())
})

test('there is no full screen button where the browser has no full screen', async () => {
  const { user } = await open()

  expect(screen.queryByRole('button', { name: 'Full screen' })).not.toBeInTheDocument()
  await user.keyboard('f')
  expect(where()).toBe('Page 1 of 24')
})

test('the keys are listed, and Escape in the list closes only the list', async () => {
  const { user, history } = await open()

  await user.click(button('Keys'))

  const dialog = screen.getByRole('dialog', { name: 'Keys' })
  expect(dialog).toHaveTextContent('Page Down')
  expect(dialog).toHaveTextContent('Escape')
  // At the top, not scrolled down to its button, where the window is small.
  expect(screen.getByRole('heading', { name: 'Keys' })).toHaveFocus()
  await expectNoViolations()
  fireEvent.keyDown(button('Done'), { key: 'Escape' })
  expect(history.location.pathname).toBe('/comics/1/read')
  await user.click(button('Done'))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})

const controls = () => [...document.querySelectorAll('.reader-bar')]
const away = () => controls().every((bar) => bar.hasAttribute('data-away'))
const shown_ = () => controls().every((bar) => !bar.hasAttribute('data-away'))
const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

test('the controls go after a while, and come back by the middle of the page or a mouse', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await open()
  expect(shown_()).toBe(true)

  await after(3500)
  expect(away()).toBe(true)
  tap(0.5)
  expect(shown_()).toBe(true)
  tap(0.5)
  expect(away()).toBe(true)
  fireEvent.pointerMove(stage(), { pointerId: 9, pointerType: 'mouse', clientX: 5, clientY: 5 })
  expect(shown_()).toBe(true)
  await after(2000)
  fireEvent.pointerMove(stage(), { pointerId: 9, pointerType: 'mouse', clientX: 9, clientY: 5 })
  await after(2000)
  expect(shown_()).toBe(true)
  await after(1500)
  expect(away()).toBe(true)
  expect(where()).toBe('Page 1 of 24')
})

test('the controls stay while one of them has the focus, and come back to take it', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { user } = await open()

  act(() => button('Next page').focus())
  await after(10_000)
  expect(shown_()).toBe(true)
  act(() => stage().focus())
  await after(3500)
  expect(away()).toBe(true)

  await user.tab()
  expect(document.activeElement?.closest('.reader-bar')).not.toBeNull()
  expect(shown_()).toBe(true)
})

/** As a browser does once something is under the pointer, which jsdom never says. */
function underPointer() {
  const matches = Element.prototype.matches
  return vi.spyOn(Element.prototype, 'matches').mockImplementation(function (this: Element, selector) {
    return selector === ':hover' || matches.call(this, selector)
  })
}

test.each([
  ['mouse', false],
  ['touch', true],
])('under a %s the controls go: %s', async (pointerType, goes) => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  await open()
  const hovered = underPointer()

  // A finger that tapped a button leaves it looking hovered for good.
  fireEvent.pointerDown(button('Two pages'), { pointerId: 1, pointerType })
  await after(10_000)

  expect(away()).toBe(goes)
  hovered.mockRestore()
})

test('the controls stay while View is open', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  smallWindow()
  const { user } = await open()

  await user.click(button('View'))
  await after(10_000)

  expect(shown_()).toBe(true)
})

test('a click on a control leaves the focus on the page, so the control can go', async () => {
  const { user } = await open()

  await user.click(button('Next page'))

  expect(stage()).toHaveFocus()
  await showing('Page 2 of 24')
})

/** The file is swapped for another while it is being read. */
function replaced(tankobox: ReturnType<typeof withPages>, pageCount: number) {
  const { server, state } = tankobox
  let scanned = false
  server.on('GET', '/api/comics/1/pages/2', (request) => {
    if (!request.url.endsWith('v=f1')) return picture()
    // The server has queued a scan, which takes a moment.
    setTimeout(() => {
      scanned = true
    }, 500)
    return json({ detail: 'Changed.', code: 'file_changed' }, 409)
  })
  server.on('GET', '/api/comics/1', () => {
    if (scanned) state.comic = { ...state.comic, fingerprint: 'f2', page_count: pageCount }
    return json(state.comic)
  })
}

test.each([
  [20, 'This comic’s file was replaced. It now has 20 pages.'],
  [24, undefined],
])('a file replaced while being read is loaded again (%i pages)', async (pageCount, notice) => {
  const tankobox = withPages()
  replaced(tankobox, pageCount)
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await user.keyboard('{ArrowRight}{ArrowRight}')
  expect(await screen.findByText(/Loading it again/)).toBeInTheDocument()

  await waitFor(() => expect(onScreen()).toEqual(['Page 3']), { timeout: 5000 })
  expect(where()).toBe(`Page 3 of ${pageCount}`)
  expect(tankobox.asked().length).toBeGreaterThan(0)
  expect(screen.queryByText(/Loading it again/)).not.toBeInTheDocument()
  if (notice) expect(screen.getByText(notice)).toBeInTheDocument()
  else expect(screen.queryByText(/was replaced/)).not.toBeInTheDocument()
  expect(tankobox.server.requests.some((r) => r.url.endsWith('/pages/2?width=800&v=f2'))).toBe(true)
  // The count that changed under the reader saves nothing.
  await pause(700)
  expect(saves(tankobox.server).every((s) => !s.finished)).toBe(true)
})

test('a file replaced by a shorter one shows its last page, and saves nothing for it', async () => {
  const tankobox = withPages({ comic: { progress: progress(2) } })
  replaced(tankobox, 2)
  renderApp('/comics/1/read')

  await waitFor(() => expect(where()).toBe('Page 2 of 2'), { timeout: 5000 })
  await pause(700)
  expect(saves(tankobox.server)).toEqual([])
})

/** As the server does: a page asked for by a fingerprint that is gone is answered with the file
 * that is there now, and only the ETag says so. */
function swapped(tankobox: ReturnType<typeof withPages>, pageCount: number, on: number) {
  const { server, state } = tankobox
  server.on('GET', '/api/comics/1', () => json(state.comic))
  server.on('GET', `/api/comics/1/pages/${on}`, (request) => {
    if (request.url.endsWith('v=f2')) return picture()
    state.comic = { ...state.comic, fingerprint: 'f2', page_count: pageCount }
    const other = picture()
    other.headers.set('ETag', `"f2-${on}-800"`)
    return other
  })
}

const comicAsked = (server: Server) => server.sent('GET', '/api/comics/1').length

test('the place is saved in the new file where the page is well short of its end', async () => {
  const tankobox = withPages()
  swapped(tankobox, 20, 3)
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')

  await user.keyboard('{ArrowRight}')

  await waitFor(() => expect(where()).toBe('Page 2 of 20'), { timeout: 5000 })
  await waitFor(() => expect(saves(tankobox.server).at(-1)).toMatchObject({ page: 1 }))
  // And the comic is not asked for again and again once its file is the right one.
  const asked = comicAsked(tankobox.server)
  await pause(2500)
  expect(comicAsked(tankobox.server)).toBe(asked)
}, 15_000)

test('a turn made in the old file never finishes the new one', async () => {
  const tankobox = withPages()
  swapped(tankobox, 3, 2)
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')

  await user.keyboard('{ArrowRight}{ArrowRight}')

  await waitFor(() => expect(where()).toBe('Page 3 of 3'), { timeout: 5000 })
  await pause(700)
  expect(saves(tankobox.server).filter((s) => s.finished || s.page === 2)).toEqual([])
})

test('where the file turns out not to have changed, the reader stops saying so', async () => {
  const { server } = withPages()
  let refused = false
  server.on('GET', '/api/comics/1/pages/1', () => {
    if (refused) return picture()
    refused = true
    return json({ detail: 'Changed.', code: 'file_changed' }, 409)
  })
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await screen.findByText(/Loading it again/)

  await user.keyboard('{ArrowRight}')

  await showing('Page 2 of 24')
  await waitFor(() => expect(screen.queryByText(/Loading it again/)).not.toBeInTheDocument())
})

/** The file is swapped and scanned while its pictures are already here, so that only the save
 * can tell. */
function refusing(tankobox: ReturnType<typeof withPages>, pageCount: number) {
  const { server, state } = tankobox
  const stored: Sent[] = []
  server.on('PUT', PROGRESS, (request) => {
    const sent = request.body as Sent
    if (sent.v !== state.comic.fingerprint) {
      return json({ detail: 'Changed.', code: 'file_changed' }, 409)
    }
    stored.push(sent)
    return json(progress(sent.page, !!sent.finished))
  })
  const replace = () => {
    state.comic = { ...state.comic, fingerprint: 'f2', page_count: pageCount }
  }
  return { replace, stored }
}

test('a save refused for a replaced file loads it again and keeps the place there', async () => {
  const tankobox = withPages()
  const { replace, stored } = refusing(tankobox, 20)
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))
  replace()

  await user.keyboard('{ArrowRight}')

  const notice = 'This comic’s file was replaced. It now has 20 pages.'
  expect(await screen.findByText(notice, {}, { timeout: 3000 })).toBeInTheDocument()
  await waitFor(() => expect(where()).toBe('Page 2 of 20'))
  await waitFor(() => expect(stored.at(-1)).toMatchObject({ page: 1, v: 'f2' }), { timeout: 3000 })
  expect(screen.queryByText('Your place couldn’t be saved.')).not.toBeInTheDocument()
})

test('a save refused for a replaced file never finishes the new one', async () => {
  const tankobox = withPages({ comic: { progress: progress(3) } })
  const { replace, stored } = refusing(tankobox, 3)
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 4']))
  replace()

  await user.keyboard('{ArrowRight}')

  await waitFor(() => expect(where()).toBe('Page 3 of 3'), { timeout: 3000 })
  await pause(700)
  expect(stored).toEqual([])
})

test('a save refused after the reader has closed stores nothing from the old file', async () => {
  const tankobox = withPages()
  const { replace, stored } = refusing(tankobox, 2)
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))
  await user.keyboard('{ArrowRight}{ArrowRight}')
  replace()

  await user.keyboard('{Escape}')

  await waitFor(() => expect(saves(tankobox.server)).not.toHaveLength(0))
  await pause(700)
  expect(saves(tankobox.server).map((s) => s.v)).toContain('f1')
  expect(stored).toEqual([])
})

/** A window that is small until it is enlarged. */
function smallWindow() {
  const query = Object.assign(new EventTarget(), { matches: true })
  vi.stubGlobal('matchMedia', () => query)
  return () =>
    act(() => {
      query.matches = false
      query.dispatchEvent(new Event('change'))
    })
}

test('View is closed when the window grows past needing it, and the controls can go', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const enlarge = smallWindow()
  const { user } = await open()
  await user.click(button('View'))

  enlarge()

  expect(button('View')).toHaveAttribute('aria-expanded', 'false')
  await after(10_000)
  expect(away()).toBe(true)
})

test('the window is called small by the same rule as the styles', () => {
  expect(readFileSync(join(import.meta.dirname, '../styles.css'), 'utf8')).toContain(`@media ${SMALL}`)
})

test('page sizes that fail are said, can be asked for again, and pair nothing until then', async () => {
  const tankobox = withPages()
  const sizes = Array.from({ length: 24 }, (_, index) => ({ index, width: 800, height: 1200 }))
  let up = false
  tankobox.server.on('GET', '/api/comics/1/pages', () =>
    up ? json(sizes) : json({ detail: 'Busy.', code: 'file_unavailable' }, 503),
  )
  const { user } = renderApp('/comics/1/read')
  await waitFor(() => expect(onScreen()).toEqual(['Page 1']))

  await waitFor(() => expect(button('Two pages')).toHaveAttribute('aria-disabled', 'true'))
  // Nothing is said over the page to someone who reads one at a time, until they ask for two.
  expect(screen.queryByText(/didn’t load/)).not.toBeInTheDocument()
  await user.click(button('Two pages'))
  expect(screen.getByText(/sizes of the pages didn’t load/)).toBeInTheDocument()
  expect(button('Two pages')).toHaveAttribute('aria-pressed', 'false')
  await expectNoViolations()

  up = true
  await user.click(button('Try again'))

  await waitFor(() => expect(screen.queryByText(/didn’t load/)).not.toBeInTheDocument())
  expect(button('Two pages')).not.toHaveAttribute('aria-disabled', 'true')
  expect(stage()).toHaveFocus()
  await user.click(button('Two pages'))
  await press(user, 'Next')
  await showing('Pages 2 and 3 of 24')
})

test('someone who reads two pages at a time is told at once that they can’t be paired', async () => {
  localStorage.setItem('tankobox.reader.comics', JSON.stringify({ mode: 'double' }))
  const tankobox = withPages()
  tankobox.server.on('GET', '/api/comics/1/pages', () =>
    json({ detail: 'Busy.', code: 'file_unavailable' }, 503),
  )

  renderApp('/comics/1/read')

  expect(await screen.findByText(/sizes of the pages didn’t load/)).toBeInTheDocument()
})

/** Gives the stage the size of the window, and what is in it a place to be scrolled to. */
function laidOut() {
  const element = stage()
  const across = (images: Iterable<HTMLImageElement>) =>
    [...images].reduce((sum, image) => sum + parseFloat(image.style.width), 0)
  const wide = () => Math.max(1024, across(element.querySelectorAll('img')))
  const tall = () => Math.max(768, parseFloat(element.querySelector('img')!.style.height))
  const at = { left: 0, top: 0 }
  const within = (to: number, most: number) => Math.max(0, Math.min(to, most))
  Object.defineProperties(element, {
    clientWidth: { get: () => 1024 },
    clientHeight: { get: () => 768 },
    scrollWidth: { get: wide },
    scrollHeight: { get: tall },
    scrollLeft: {
      get: () => within(at.left, wide() - 1024),
      set: (to: number) => void (at.left = within(to, wide() - 1024)),
    },
    scrollTop: {
      get: () => within(at.top, tall() - 768),
      set: (to: number) => void (at.top = within(to, tall() - 768)),
    },
  })
  const move = (left: number, top: number) => {
    element.scrollLeft = left
    element.scrollTop = top
    fireEvent.scroll(element)
  }
  /** The middle of the window, as shares of what is in it. */
  const middle = () => [
    (element.scrollLeft + 512) / wide(),
    (element.scrollTop + 384) / tall(),
  ]
  // Each page stands to the right of the ones before it.
  const rects = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect')
  rects.mockImplementation(function (this: HTMLElement) {
    const slots = [...element.querySelectorAll<HTMLElement>('[data-page]')]
    const before = slots.slice(0, Math.max(0, slots.indexOf(this)))
    const left = slots.includes(this)
      ? across(before.map((slot) => slot.querySelector('img')!)) - element.scrollLeft
      : 0
    const width = slots.includes(this) ? across(this.querySelectorAll('img')) : 1024
    return { left, right: left + width, width } as DOMRect
  })
  onTestFinished(() => rects.mockRestore())
  return { move, middle, element }
}

test.each([
  // Where the third page starts, in two pages at 400%: it is 2048 wide, as alone.
  ['comics', 2048],
  ['manga', 0],
] as const)(
  'Two pages, switched while zoomed, keeps the page being read (%s)',
  async (type, third) => {
    const { user } = await open({ type })
    await user.click(button('Two pages'))
    await press(user, 'Next')
    await showing('Pages 2 and 3 of 24')
    await waitFor(() => expect(onScreen()).toHaveLength(2))
    const { move, element } = laidOut()
    const step = async (name: string) => {
      await user.click(button(name))
      fireEvent.scroll(element)
    }
    while (screen.getByTestId('zoom').textContent !== '400%') await step('Zoom in')
    // The middle of the window at the middle of the third page.
    move(third + 1024 - 512, 0)

    await step('Two pages')
    await showing('Page 3 of 24')
    await waitFor(() => expect(onScreen()).toEqual(['Page 3']))
    expect(element.scrollLeft).toBe(1024 - 512)

    await step('Two pages')
    await showing('Pages 2 and 3 of 24')
    await waitFor(() => expect(onScreen()).toHaveLength(2))
    expect(element.scrollLeft).toBe(third + 1024 - 512)
  },
)

test('Two pages at the start of a zoomed manga pair keeps the page on the right', async () => {
  const { user } = await open({ type: 'manga' })
  await user.click(button('Two pages'))
  await press(user, 'Next')
  await waitFor(() => expect(onScreen()).toHaveLength(2))
  const { element } = laidOut()
  while (screen.getByTestId('zoom').textContent !== '400%') {
    await user.click(button('Zoom in'))
    fireEvent.scroll(element)
  }
  // Untouched: at its right side, three quarters across the second page.
  expect(element.scrollLeft).toBe(4096 - 1024)

  await user.click(button('Two pages'))

  await showing('Page 2 of 24')
  await waitFor(() => expect(element.scrollLeft).toBe(0.75 * 2048 - 512))
})

test('zooming out and in again, and stepping the zoom, keep the region being read', async () => {
  const { user } = await open()
  const { move, middle, element } = laidOut()
  const step = async (name: string) => {
    await user.click(button(name))
    // As a browser does, once it has clamped what no longer fits.
    fireEvent.scroll(element)
  }
  for (let n = 0; n < 10; n++) await step('Zoom in')
  expect(screen.getByTestId('zoom')).toHaveTextContent('400%')
  move(500, 1200)
  const [x, y] = middle()

  await step('Zoom out')
  expect(middle()[0]).toBeCloseTo(x!, 2)
  expect(middle()[1]).toBeCloseTo(y!, 2)

  await step('Zoom in')
  await step('Fit page')
  expect([element.scrollLeft, element.scrollTop]).toEqual([0, 0])
  await step('Zoom in')
  while (screen.getByTestId('zoom').textContent !== '400%') await step('Zoom in')

  expect(middle()[0]).toBeCloseTo(x!, 2)
  expect(middle()[1]).toBeCloseTo(y!, 2)
})

test.each([
  ['comics', 'left'],
  ['manga', 'right'],
] as const)('a page not moved about stays at its start when zoomed (%s)', async (type, side) => {
  const { user } = await open({ type })
  const { element } = laidOut()

  for (let n = 0; n < 6; n++) await user.click(button('Zoom in'))

  const most = element.scrollWidth - 1024
  expect(most).toBeGreaterThan(0)
  expect(element.scrollLeft).toBe(side === 'left' ? 0 : most)
  expect(element.scrollTop).toBe(0)
})

test('the bottom bar leaves the top one its own height, whatever that is', async () => {
  let height = 157
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
    configurable: true,
    get(this: HTMLElement) {
      return this.matches('.reader-bar.top') ? height : 0
    },
  })
  onTestFinished(() => void Reflect.deleteProperty(HTMLElement.prototype, 'offsetHeight'))
  await open()
  const bottom = () => document.querySelector<HTMLElement>('.reader-bar.bottom')!
  expect(bottom().style.getPropertyValue('--top-bar')).toBe('157px')

  height = 61
  // As larger text, or a turned phone, would tell it.
  setGridWidth(800)

  await waitFor(() => expect(bottom().style.getPropertyValue('--top-bar')).toBe('61px'))
  expect(readFileSync(join(__dirname, '../styles.css'), 'utf8')).toContain(
    'max-height: calc(100% - var(--top-bar, 4rem));',
  )
})

test('a smaller zoom that has no room for the place does not forget it', async () => {
  const { user } = await open()
  const { move, middle, element } = laidOut()
  const step = async (name: string) => {
    await user.click(button(name))
    fireEvent.scroll(element)
  }
  for (let n = 0; n < 10; n++) await step('Zoom in')
  move(1000, 2200)
  const [x, y] = middle()

  // As far out as the whole page, and back through every step between.
  for (let n = 0; n < 10; n++) await step('Zoom out')
  for (let n = 0; n < 10; n++) await step('Zoom in')

  expect(screen.getByTestId('zoom')).toHaveTextContent('400%')
  expect(middle()[0]).toBeCloseTo(x!, 2)
  expect(middle()[1]).toBeCloseTo(y!, 2)
})
