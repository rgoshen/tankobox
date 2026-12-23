import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, onTestFinished, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { setGridWidth } from '../test/layout'
import { onScreen, showing, stage, swipe, tap, where, withPages } from '../test/reader'
import { picture } from '../test/pages'
import { renderApp } from '../test/render'
import { json } from '../test/server'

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
  return { page, finished, last_read_at: '2026-05-01T00:00:00Z' }
}

test('page sizes that fail are said where pairs are wanted, and can be asked for again', async () => {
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
