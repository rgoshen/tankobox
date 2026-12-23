/** Keeping the place: saves that fail, readings elsewhere, and where a comic opens. */
import { act, screen, waitFor } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { showing, where, withPages } from '../test/reader'
import { renderApp } from '../test/render'
import { json, type Server } from '../test/server'

const PROGRESS = '/api/comics/1/progress'
type Sent = { page: number; finished?: boolean; reader?: string; sequence?: number }
const saves = (server: Server) => server.sent('PUT', PROGRESS).map((r) => r.body as Sent)
const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const at = (page: number, finished = false, day = 1) => ({
  page,
  finished,
  last_read_at: `2026-05-0${day}T00:00:00Z`,
})
type Told = Sent & { age?: number; heard?: number; v?: string }

/** A server whose saves fail until told otherwise. */
function failing(options: Parameters<typeof withPages>[0] = {}) {
  const tankobox = withPages(options)
  const { server, state } = tankobox
  const link = { up: false, status: 500 }
  server.on('PUT', PROGRESS, (request) => {
    if (!link.up) return json({ detail: 'Broke.' }, link.status)
    const { page, finished } = request.body as Sent
    const was = state.comic.progress
    state.comic = { ...state.comic, progress: at(page, finished ?? !!was?.finished, 9) }
    return json(state.comic.progress)
  })
  return { ...tankobox, link }
}

/** Reads on to page 3 and closes the reader while saving fails. */
async function leftUnsaved(options: Parameters<typeof withPages>[0] = {}) {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const tankobox = failing(options)
  const app = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await app.user.keyboard('{ArrowRight}{ArrowRight}{Escape}')
  await screen.findByText(/page 3, isn’t saved yet/)
  return { ...tankobox, ...app }
}

test('a failed save is tried again, after longer waits, with the reader closed', async () => {
  const { server, link } = await leftUnsaved()
  expect(screen.getByRole('link', { name: 'Continue on page 3' })).toBeInTheDocument()
  const tried = saves(server).length

  await after(5000)
  expect(saves(server)).toHaveLength(tried + 1)
  await after(5000)
  expect(saves(server)).toHaveLength(tried + 1)
  await after(5000)
  expect(saves(server)).toHaveLength(tried + 2)
  link.up = true
  await after(20_000)

  await waitFor(() => expect(screen.queryByText(/isn’t saved yet/)).not.toBeInTheDocument())
  expect(saves(server).at(-1)).toMatchObject({ page: 2 })
  const done = saves(server).length
  await after(120_000)
  expect(saves(server)).toHaveLength(done)
})

test('opening the reader again goes to the place still waiting', async () => {
  const { user } = await leftUnsaved()

  await user.click(screen.getByRole('link', { name: 'Continue on page 3' }))

  await showing('Page 3 of 24')
})

test('Mark as unread is not undone by a save that was waiting', async () => {
  const { server, link, state, user } = await leftUnsaved()
  link.up = true
  const before = saves(server).length

  await user.click(screen.getByRole('button', { name: 'Mark as unread' }))
  await after(120_000)

  expect(saves(server)).toHaveLength(before + 1)
  const mark = saves(server).at(-1)!
  expect(mark).toMatchObject({ page: 0, finished: false })
  // Under the reader's name, and after anything of its that may still arrive.
  expect(mark.reader).toBe(saves(server)[0]!.reader)
  expect(mark.sequence).toBeGreaterThan(Math.max(...saves(server).slice(0, -1).map((s) => s.sequence!)))
  expect(state.comic.progress).toMatchObject({ page: 0, finished: false })
  expect(screen.queryByText(/isn’t saved yet/)).not.toBeInTheDocument()
})

test('a retry is left to the server to judge, which keeps a newer reading elsewhere', async () => {
  const { server, state } = await leftUnsaved()
  const theirs = at(20, false, 3)
  // As the server answers a report that was overtaken: with what it has, unchanged.
  server.on('PUT', PROGRESS, () => json(theirs))
  state.comic = { ...state.comic, progress: theirs }
  const before = saves(server).length

  await after(120_000)

  expect(saves(server)).toHaveLength(before + 1)
  expect(saves(server).at(-1)).toMatchObject({ page: 2 })
  await waitFor(() => expect(screen.queryByText(/isn’t saved yet/)).not.toBeInTheDocument())
  expect(screen.getByTestId('progress')).toHaveTextContent('Page 21 of 24')
})

test('a place turned to after a reading elsewhere is sent again when its save fails', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { state, link } = failing()
  link.up = true
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  await after(1000)
  // Another reader goes on to page 6, then this one turns to page 3 and its save fails.
  state.comic = { ...state.comic, progress: at(5, false, 3) }
  link.up = false
  await user.keyboard('{ArrowRight}')
  await screen.findByText('Your place couldn’t be saved.')
  link.up = true

  await after(10_000)

  expect(state.comic.progress).toMatchObject({ page: 2 })
  expect(screen.queryByText(/couldn’t be saved/)).not.toBeInTheDocument()
})

test('a retry never finishes a file that has replaced the one read', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server, link, state } = failing()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{End}{Escape}')
  await screen.findByText(/isn’t saved yet/)
  state.comic = { ...state.comic, fingerprint: 'f2', page_count: 9 }
  link.up = true
  const before = saves(server).length

  await after(120_000)

  expect(saves(server)).toHaveLength(before)
})

test('signing out drops what is waiting', async () => {
  const { server, link, user } = await leftUnsaved()
  link.up = true

  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  await screen.findByRole('button', { name: /sign in/i })
  const before = saves(server).length
  await after(120_000)

  expect(saves(server)).toHaveLength(before)
})

test('a comic that is gone is not tried again', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server, link } = failing()
  link.status = 404
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')

  await user.keyboard('{ArrowRight}')
  await after(120_000)

  expect(saves(server)).toHaveLength(1)
  expect(screen.queryByText(/couldn’t be saved/)).not.toBeInTheDocument()
})

function hide(hidden: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
  act(() => void document.dispatchEvent(new Event('visibilitychange')))
}

test('hiding the tab saves at once, and showing it again does not', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')

  hide(false)
  expect(saves(server)).toHaveLength(0)
  hide(true)

  expect(saves(server)).toHaveLength(1)
})

test('a save that failed on hiding is sent again on closing', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server, link } = failing()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  hide(true)
  await screen.findByText('Your place couldn’t be saved.')
  hide(false)
  link.up = true

  await user.keyboard('{Escape}')

  await waitFor(() => expect(saves(server)).toHaveLength(2))
})

test('a place whose pictures have not come is checked against the file first', async () => {
  const { server, state } = withPages()
  server.on('GET', '/api/comics/1/pages/23', () => new Promise<Response>(() => {}))
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  state.comic = { ...state.comic, fingerprint: 'f2', page_count: 9 }

  await user.keyboard('{End}{Escape}')
  await screen.findByTestId('progress')
  await new Promise((resolve) => setTimeout(resolve, 700))

  expect(saves(server)).toEqual([])
})

test.each([
  [at(5, true), 'Page 6 of 24'],
  [at(23, true), 'Page 1 of 24'],
  [at(0, true), 'Page 1 of 24'],
  [at(23, false), 'Page 24 of 24'],
])('a comic read to %o opens at %s', async (progress, place) => {
  withPages({ comic: { progress } })
  renderApp('/comics/1/read')

  await showing(place)
})

/** Goes to the comic's page and, by the browser's Back, returns to the same entry. */
async function leaveAndReturn(app: ReturnType<typeof renderApp>, meanwhile: () => void) {
  act(() => app.history.push('/comics/1'))
  await screen.findByTestId('progress')
  meanwhile()
  act(() => app.history.back())
  await waitFor(() => expect(where()).toBeDefined())
}

test('an entry of the history gives way to a newer reading elsewhere', async () => {
  const { state, server } = withPages()
  const app = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await app.user.keyboard('{ArrowRight}{ArrowRight}')

  await leaveAndReturn(app, () => {
    state.comic = { ...state.comic, progress: at(20, false, 3) }
  })

  await showing('Page 21 of 24')
  expect(saves(server)).toHaveLength(1)
})

test('an entry of the history is kept while nothing newer is known', async () => {
  const { dropSavers } = await import('../reader/useProgress')
  const { server } = failing()
  const app = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await app.user.keyboard('{ArrowRight}{ArrowRight}')

  // As after a reload, with a save that never arrived.
  await leaveAndReturn(app, dropSavers)

  await showing('Page 3 of 24')
  expect(saves(server).length).toBeGreaterThan(0)
})

test('a retry says how old its place is, so that a newer reading elsewhere wins', async () => {
  const { server, link } = await leftUnsaved()
  await after(1000)
  link.up = true
  const before = saves(server).length

  await after(30_000)

  const retry = saves(server).at(-1) as Told
  expect(saves(server).length).toBeGreaterThan(before)
  expect(retry.age).toBeGreaterThanOrEqual(5000)
  expect(retry.heard).toBe(0)
})

test('closing just after a failure says how old the place is', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server, link } = failing()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  await screen.findByText('Your place couldn’t be saved.')
  await after(3000)

  link.up = true
  await user.keyboard('{Escape}')

  await waitFor(() => expect((saves(server).at(-1) as Told).age).toBeGreaterThanOrEqual(3000))
})

test('a place made after an answer says which report that was', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  await after(1000)
  await user.keyboard('{ArrowRight}')
  await after(1000)

  const [first, second] = saves(server) as Told[]
  expect(first!.heard).toBe(0)
  expect(second!.heard).toBe(first!.sequence)
})

test('a place made after a mark was answered says it was that report', async () => {
  const { server, link, user } = await leftUnsaved()
  await after(1000)
  link.up = true
  await user.click(screen.getByRole('button', { name: 'Mark as unread' }))
  await after(1000)
  const mark = saves(server).at(-1)!

  await user.click(screen.getByRole('link', { name: 'Read' }))
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  await after(1000)

  expect((saves(server).at(-1) as Told).heard).toBe(mark.sequence)
})

test('a refused old place leaves what the server has on show', async () => {
  const { server, state } = await leftUnsaved()
  // As the server answers a report that was overtaken: with what it has, unchanged. Read
  // elsewhere to a page that was sent from here, which the page number cannot tell apart.
  const theirs = at(1, false, 3)
  server.on('PUT', PROGRESS, () => json(theirs))
  state.comic = { ...state.comic, progress: theirs }

  await after(120_000)

  await waitFor(() => expect(screen.queryByText(/isn’t saved yet/)).not.toBeInTheDocument())
  expect(screen.getByTestId('progress')).toHaveTextContent('Page 2 of 24')
})

test('a clock set back or forward never gives an age the server refuses', async () => {
  const { server, link } = await leftUnsaved()
  await after(1000)
  link.up = true
  vi.setSystemTime(Date.now() + 5e12)

  await after(30_000)

  expect((saves(server).at(-1) as Told).age).toBe(1e12)
})

test('each attempt of a save says how old the place is by then', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  let busy = 2
  server.on('PUT', PROGRESS, () =>
    busy-- > 0
      ? json({ detail: 'Busy.', code: 'database_busy' }, 503, { 'Retry-After': '2' })
      : json(at(1)),
  )
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')

  await user.keyboard('{ArrowRight}')
  await after(10_000)

  const [first, second, third] = (saves(server) as Told[]).map((s) => s.age!)
  expect(second! - first!).toBeGreaterThanOrEqual(2000)
  expect(third! - second!).toBeGreaterThanOrEqual(2000)
})

test('a retry keeps the place in a longer file, without finishing it', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server, link, state } = failing()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{End}{Escape}')
  await screen.findByText(/isn’t saved yet/)
  state.comic = { ...state.comic, fingerprint: 'f2', page_count: 30 }
  link.up = true
  const before = saves(server).length

  await after(120_000)

  expect(saves(server)).toHaveLength(before + 1)
  expect(saves(server).at(-1)).toMatchObject({ page: 23 })
  expect(saves(server).at(-1)!.finished).toBeUndefined()
})
