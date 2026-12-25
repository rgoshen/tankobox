/** Reading a comic again: each reading is named, and the end of one is never lost. */
import { act, screen, waitFor } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { showing, withPages } from '../test/reader'
import { renderApp } from '../test/render'
import { detail, json, library, Server } from '../test/server'

const PROGRESS = '/api/comics/1/progress'
type Sent = {
  page: number
  finished?: boolean
  reader?: string
  sequence?: number
  reading?: string
  past?: boolean
}
const saves = (server: Server) => server.sent('PUT', PROGRESS).map((r) => r.body as Sent)
const owed = (server: Server) => saves(server).filter((s) => s.past)
const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
const kept = () => sessionStorage.getItem('tankobox.reading') ?? ''
const at = (page: number, status: 'read' | 'in_progress' | 'unread', day = 1) => ({
  page,
  finished: status === 'read',
  status,
  status_changed_at: null,
  last_read_at: `2026-05-0${day}T00:00:00Z`,
})

test('every save of one opening names one reading, and the next opening another', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  await after(1000)
  await user.keyboard('{ArrowRight}')
  await after(1000)
  const first = saves(server).map((s) => s.reading)
  expect(first).toHaveLength(2)
  expect(first[0]).toMatch(/^[0-9a-f]{32}$/)
  expect(first[1]).toBe(first[0])
  // A reload would find it, to go on as the same reading.
  expect(kept()).toContain(first[0])

  await user.keyboard('{Escape}')
  // Going back to this place in the history is another reading.
  expect(kept()).not.toContain(first[0])
  await user.click(await screen.findByRole('link', { name: /^Continue/ }))
  await showing('Page 3 of 24')
  await user.keyboard('{ArrowRight}')
  await after(1000)

  expect(saves(server).at(-1)!.reading).not.toBe(first[0])
})

test('a reload goes on with the same reading', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  const { user, history } = renderApp('/comics/1/read')
  // As the browser has it after a reload, put there before the comic has come.
  const entry = { page: 3, saved: 3, seen: null, reading: 'before-the-reload' }
  const key = history.location.state.__TSR_key ?? ''
  sessionStorage.setItem('tankobox.reading', JSON.stringify([[key, entry]]))
  await showing('Page 4 of 24')

  await user.keyboard('{ArrowRight}')
  await after(1000)

  expect(saves(server)).toMatchObject([{ page: 4, reading: 'before-the-reload' }])
})

/** Reads to the end, which is saved, and goes back to the first page. */
async function endAndBack(back = '{Home}') {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const tankobox = withPages()
  const app = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await app.user.keyboard('{End}')
  await after(1000)
  await app.user.keyboard(back)
  await after(1000)
  return { ...tankobox, ...app }
}

test('turning on from the first page, after the end, is reading it again', async () => {
  const { server, user } = await endAndBack()
  const first = saves(server)[0]!.reading
  // Being back on the first page changes nothing.
  expect(saves(server).at(-1)!.reading).toBe(first)

  await user.keyboard('{ArrowRight}')
  await after(1000)
  const again = saves(server).at(-1)!
  expect(again).toMatchObject({ page: 1 })
  expect(again.finished).toBeUndefined()
  expect(again.reading).not.toBe(first)

  // Paging on, and back to the first page and on again, is the same new reading.
  await user.keyboard('{ArrowRight}{Home}{ArrowRight}')
  await after(1000)
  expect(saves(server).at(-1)!.reading).toBe(again.reading)
  await user.keyboard('{End}')
  await after(1000)
  expect(saves(server).at(-1)).toMatchObject({ finished: true, reading: again.reading })
  // Which has an end of its own to be read again after.
  await user.keyboard('{Home}{ArrowRight}')
  await after(1000)
  expect(saves(server).at(-1)!.reading).not.toBe(again.reading)
  // Both ends were saved, so nothing is owed.
  expect(owed(server)).toEqual([])
})

test.each([
  ['paging back a few pages and on', '{ArrowLeft}{ArrowLeft}{ArrowLeft}', '{ArrowRight}'],
  ['jumping from the first page to the last', '{Home}', '{End}'],
])('%s, after the end, is still the same reading', async (_name, back, on) => {
  const { server, user } = await endAndBack(back)
  const before = saves(server).at(-1)!.reading

  await user.keyboard(on)
  await after(1000)

  expect(saves(server).at(-1)!.reading).toBe(before)
})

test('turning on from the first page without having seen the end is the same reading', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{ArrowRight}')
  await after(1000)
  await user.keyboard('{Home}{ArrowRight}')
  await after(1000)

  expect(new Set(saves(server).map((s) => s.reading)).size).toBe(1)
})

test('a reload after the end still reads it again from the first page', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = withPages()
  const { user, history } = renderApp('/comics/1/read')
  const entry = { page: 0, saved: 0, seen: null, reading: 'before-the-reload', ended: true }
  const key = history.location.state.__TSR_key ?? ''
  sessionStorage.setItem('tankobox.reading', JSON.stringify([[key, entry]]))
  await showing('Page 1 of 24')

  await user.keyboard('{ArrowRight}')
  await after(1000)

  expect(saves(server)).toHaveLength(1)
  expect(saves(server)[0]!.reading).not.toBe('before-the-reload')
})

test('what a reload would find says that the end has been seen', async () => {
  await endAndBack()

  expect(kept()).toContain('"ended":true')
})

test('an end not yet saved is still sent when the comic is read again', async () => {
  const { server } = failing()
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await user.keyboard('{End}')
  await after(1000)
  const first = saves(server)[0]!.reading

  await user.keyboard('{Home}{ArrowRight}')
  await after(1000)

  expect(owed(server)).toEqual([
    expect.objectContaining({ finished: true, reading: first }),
  ])
})

/** A server that refuses every save but what `takes` allows. */
function failing() {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const tankobox = withPages()
  const { server, state } = tankobox
  const link = { up: false, status: 500, code: undefined as string | undefined }
  server.on('PUT', PROGRESS, (request) => {
    if (!link.up) return json({ detail: 'Broke.', code: link.code }, link.status)
    const { page, finished, past } = request.body as Sent
    const taken = at(page, finished ? 'read' : 'in_progress', 9)
    if (!past) state.comic = { ...state.comic, progress: taken }
    // There is always a record to answer with, as an owed end makes one where there is none.
    return json(state.comic.progress ?? taken)
  })
  return { ...tankobox, link }
}

/** Reads to the end and closes while saving fails. */
async function endUnsaved() {
  const tankobox = failing()
  const app = renderApp('/comics/1/read')
  await showing('Page 1 of 24')
  await app.user.keyboard('{End}{Escape}')
  await screen.findByText(/page 24, isn’t saved yet/)
  return { ...tankobox, ...app }
}

/** Opens the reader again over an unsaved end, and turns back a page. */
async function readOn(app: Awaited<ReturnType<typeof endUnsaved>>) {
  await app.user.click(screen.getByRole('link', { name: /^(Read again|Continue)/ }))
  await showing('Page 24 of 24')
  await app.user.keyboard('{ArrowLeft}')
}

test('an end not yet saved is sent for the history when a new reading takes its place', async () => {
  const app = await endUnsaved()
  const { server, link } = app
  const first = saves(server)[0]!.reading
  link.up = true

  await readOn(app)
  await after(1000)

  expect(owed(server)).toEqual([
    expect.objectContaining({ page: 23, finished: true, reading: first }),
  ])
  // Without a place in the count, so that it makes no newer save look late, but under the
  // reader's name, so that a record it makes is known for ours.
  expect(owed(server)[0]!.sequence).toBeUndefined()
  expect(owed(server)[0]!.reader).toBe(saves(server)[0]!.reader)
  const newer = saves(server).at(-1)!
  expect(newer).toMatchObject({ page: 22 })
  expect(newer.reading).not.toBe(first)
  expect(newer.finished).toBeUndefined()
  await after(120_000)
  expect(owed(server)).toHaveLength(1)
})

test('an end owed is tried again until it is taken', async () => {
  const app = await endUnsaved()
  const { server, link } = app
  await readOn(app)
  await after(1000)
  const tried = owed(server).length
  expect(tried).toBe(1)

  await after(5000)
  expect(owed(server)).toHaveLength(2)
  link.up = true
  await after(60_000)
  const done = owed(server).length
  await after(120_000)

  expect(owed(server)).toHaveLength(done)
})

test.each([
  [404, undefined],
  [409, 'file_changed'],
])('an end owed is given up where the answer is %i', async (status, code) => {
  const app = await endUnsaved()
  const { server, link } = app
  link.status = status
  link.code = code

  await readOn(app)
  await after(200_000)

  expect(owed(server)).toHaveLength(1)
})

test('an end overtaken by a reading elsewhere still reaches the server', async () => {
  const { server, state } = await endUnsaved()
  const first = saves(server)[0]!.reading
  const theirs = at(2, 'in_progress', 3)
  // The server moves nothing for it, and adds it to the history.
  server.on('PUT', PROGRESS, () => json(theirs))
  state.comic = { ...state.comic, progress: theirs }

  await after(120_000)

  expect(saves(server).at(-1)).toMatchObject({ page: 23, reading: first, finished: true })
  await waitFor(() => expect(screen.queryByText(/isn’t saved yet/)).not.toBeInTheDocument())
})

test('marking as unread over an unsaved end still records it', async () => {
  const { server, link, user } = await endUnsaved()
  const first = saves(server)[0]!.reading
  link.up = true

  await user.click(screen.getByRole('button', { name: 'Mark as unread' }))
  await after(1000)

  const [mark, past] = saves(server).slice(-2)
  expect(mark).toMatchObject({ page: 0, finished: false })
  expect(past).toMatchObject({ past: true, reading: first, finished: true })
})

test('signing out drops an end that is owed', async () => {
  const app = await endUnsaved()
  const { server } = app
  await readOn(app)
  await after(1000)

  await app.user.keyboard('{Escape}')
  await app.user.click(await screen.findByRole('button', { name: 'Sign out' }))
  await screen.findByRole('button', { name: /sign in/i })
  const before = saves(server).length
  await after(200_000)

  expect(saves(server)).toHaveLength(before)
})

test('closing the page sends an end that is owed', async () => {
  const app = await endUnsaved()
  const { server } = app
  await readOn(app)
  await after(1000)
  const tried = owed(server).length

  act(() => void window.dispatchEvent(new Event('pagehide')))

  expect(owed(server)).toHaveLength(tried + 1)
  expect(server.sent('PUT', PROGRESS).at(-1)!.keepalive).toBe(true)
})

test('a finished comic being read again shows where it has got to before the server answers', async () => {
  const { server } = withPages({ comic: { progress: at(23, 'read') } })
  server.on('PUT', PROGRESS, () => new Promise<Response>(() => {}))
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')

  await user.keyboard('{ArrowRight}{Escape}')

  await waitFor(() => expect(screen.getByTestId('progress')).toHaveTextContent('Page 2 of 24'))
})

function page(progress: ReturnType<typeof at> | null, reads: string[] = []) {
  const server = new Server()
  server.libraries = [library()]
  server.on('GET', '/api/comics/1', () => json(detail({ page_count: 24, progress, reads })))
  return { server, ...renderApp('/comics/1') }
}

test.each([
  [at(0, 'in_progress'), 'Page 1 of 24', 'Continue on page 1'],
  [at(5, 'read'), 'Read', 'Read again'],
  [at(0, 'unread'), 'Not read', 'Read'],
])('a comic stored as %o says %s and offers %s', async (progress, status, action) => {
  page(progress)

  expect(await screen.findByTestId('progress')).toHaveTextContent(status)
  expect(screen.getByRole('link', { name: action })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Mark as unread' })).toHaveAttribute(
    'aria-disabled',
    String(progress.status === 'unread'),
  )
  expect(screen.getByRole('button', { name: 'Mark as read' })).toHaveAttribute(
    'aria-disabled',
    String(progress.status === 'read'),
  )
})

const day = (when: string) =>
  new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(when))
const times = (count: number) =>
  Array.from({ length: count }, (_, n) => `2026-0${8 - n}-15T12:00:00Z`)

test('the history says how often and when a comic was read, newest first', async () => {
  const reads = times(2)
  page(at(23, 'read'), reads)

  const history = await screen.findByRole('region', { name: 'Reading history' })

  expect(history).toHaveTextContent('Read 2 times')
  expect([...history.querySelectorAll('time')].map((t) => t.textContent)).toEqual(reads.map(day))
  expect(history.querySelector('details')).toBeNull()
  await expectNoViolations()
})

test('older reads are folded away', async () => {
  const reads = times(8)
  const { user } = page(at(23, 'read'), reads)

  const history = await screen.findByRole('region', { name: 'Reading history' })

  expect(history).toHaveTextContent('Read 8 times')
  const folded = history.querySelector('details')!
  expect(folded.querySelectorAll('time')).toHaveLength(3)
  expect(folded).not.toHaveAttribute('open')
  await user.click(screen.getByText('3 earlier'))
  expect(folded).toHaveAttribute('open')
  await expectNoViolations()
})

test('a comic never read has no history', async () => {
  page(null)

  await screen.findByTestId('progress')

  expect(screen.queryByRole('region', { name: 'Reading history' })).not.toBeInTheDocument()
})

test('once read is said, a single time is said as such', async () => {
  page(at(23, 'read'), times(1))

  expect(await screen.findByRole('region', { name: 'Reading history' })).toHaveTextContent(
    'Read once',
  )
})

test.each(['the reader reaching the end', 'Mark as read'])(
  'the history is asked for again after %s',
  async (how) => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { server, state } = withPages()
    server.on('PUT', PROGRESS, () => {
      state.comic = { ...state.comic, progress: at(23, 'read'), reads: times(1) }
      return json(state.comic.progress)
    })
    const { user } = renderApp(how === 'Mark as read' ? '/comics/1' : '/comics/1/read')
    if (how === 'Mark as read') {
      await user.click(await screen.findByRole('button', { name: how }))
    } else {
      await showing('Page 1 of 24')
      await user.keyboard('{End}{Escape}')
    }
    await after(1000)

    expect(await screen.findByRole('region', { name: 'Reading history' })).toHaveTextContent(
      'Read once',
    )
  },
)

test('a place newer than an owed end that made the first record is still saved', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server, state } = withPages()
  let up = false
  server.on('PUT', PROGRESS, (request) => {
    const { page, finished, past } = request.body as Sent
    // Only the owed end gets through at first, and is all the server has.
    if (!past && !up) return json({ detail: 'Broke.' }, 500)
    const progress = at(page, finished ? 'read' : 'in_progress', past ? 3 : 9)
    state.comic = { ...state.comic, progress }
    return json(progress)
  })
  const { user } = renderApp('/comics/1/read')
  await showing('Page 1 of 24')

  // So quickly that the end is owed before it was ever sent.
  await user.keyboard('{End}{Home}{ArrowRight}')
  await after(1000)
  expect(owed(server)).toHaveLength(1)
  up = true
  await after(70_000)

  expect(state.comic.progress).toMatchObject({ page: 1 })
})
