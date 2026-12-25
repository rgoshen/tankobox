/** A tab left on the setup or login page, while another tab has moved the app on. */
import { act, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, test, vi } from 'vitest'

import { renderApp } from './test/render'
import { heading } from './test/screen'
import { json, Server } from './test/server'
import { CHECK_LIMIT_MS } from './useOnReturn'

afterEach(() => vi.restoreAllMocks())

/** The window gets the focus, as when coming back to it from another one. */
const focus = () => act(() => void window.dispatchEvent(new Event('focus')))

/** The tab is shown or hidden. */
function show(state: DocumentVisibilityState) {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
  act(() => void document.dispatchEvent(new Event('visibilitychange')))
}

/** Long enough for anything a return to the page sets off. */
const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 20)))

const RETURNS = [
  ['gets the focus', focus],
  ['is shown again', () => show('visible')],
] as const

async function leftOnSetup() {
  const server = new Server()
  server.setupNeeded = true
  server.signedIn = false
  const app = renderApp('/setup')
  await heading('Create your admin account')
  await app.user.type(screen.getByLabelText('Setup code'), 'ABCD2345')
  return { server, ...app }
}

async function leftOnLogin(at = '/login') {
  const server = new Server()
  server.signedIn = false
  const app = renderApp(at)
  await heading('Sign in')
  await app.user.type(screen.getByLabelText('Username'), 'sam')
  return { server, ...app }
}

describe.each(RETURNS)('when a leftover tab %s', (_, comeBack) => {
  test('setup finished and signed in elsewhere: the app is shown', async () => {
    const { server, history } = await leftOnSetup()
    server.setupNeeded = false
    server.signedIn = true

    comeBack()

    await heading('Libraries')
    expect(history.location.pathname).toBe('/')
  })

  test('setup finished, this browser not signed in: the login page is shown', async () => {
    const { server, history } = await leftOnSetup()
    server.setupNeeded = false

    comeBack()

    await heading('Sign in')
    expect(history.location.pathname).toBe('/login')
  })

  test('signed in elsewhere: the login page goes where it was to go', async () => {
    const { server, history } = await leftOnLogin('/login?from=%2Fadd')
    server.signedIn = true

    comeBack()

    await heading('Where is your library?')
    expect(history.location.href).toBe('/add')
  })
})

test('while setup is still needed, what was typed stays', async () => {
  const { server, history } = await leftOnSetup()

  focus()
  show('visible')
  await settle()

  expect(screen.getByLabelText('Setup code')).toHaveValue('ABCD2345')
  expect(history.location.pathname).toBe('/setup')
  expect(server.sent('GET', '/api/me')).toHaveLength(0)
})

test('while signed out, what was typed on the login page stays', async () => {
  const { history } = await leftOnLogin()

  focus()
  await settle()

  expect(screen.getByLabelText('Username')).toHaveValue('sam')
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(history.location.pathname).toBe('/login')
})

test.each(['/api/setup', '/api/me'])('a failed %s request changes nothing', async (path) => {
  const { server, history } = await leftOnSetup()
  server.setupNeeded = false
  server.signedIn = true
  server.on('GET', path, () => json({ detail: 'Broken.' }, 500))

  focus()
  await settle()

  expect(screen.getByLabelText('Setup code')).toHaveValue('ABCD2345')
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(history.location.pathname).toBe('/setup')
})

test('a failed request leaves the login page alone', async () => {
  const { server, history } = await leftOnLogin()
  server.on('GET', '/api/me', () => Promise.reject(new TypeError('down')))

  focus()
  await settle()

  expect(screen.getByLabelText('Username')).toHaveValue('sam')
  expect(history.location.pathname).toBe('/login')
})

test('the server is asked only on coming back, never on a timer or when hidden', async () => {
  const { server } = await leftOnSetup()
  const asked = () => server.sent('GET', '/api/setup').length
  const before = asked()

  show('hidden')
  await settle()
  expect(asked()).toBe(before)

  vi.restoreAllMocks()
  focus()
  await waitFor(() => expect(asked()).toBe(before + 1))
})

test('creating the account here still asks where the library is', async () => {
  const { server, user, history } = await leftOnSetup()
  server.on('POST', '/api/setup', () => {
    server.setupNeeded = false
    server.signedIn = true
    // As when a password manager's window closes while the answer is on its way.
    window.dispatchEvent(new Event('focus'))
    return new Promise((resolve) => setTimeout(() => resolve(json({ username: 'sam' }, 201)), 30))
  })
  await user.type(screen.getByLabelText('Username'), 'sam')
  await user.type(screen.getByLabelText('Password'), 'not a real password')

  await user.click(screen.getByRole('button', { name: 'Create account' }))

  await heading('Where is your library?')
  await settle()
  expect(history.location.pathname).toBe('/add')
})

/** A request that is answered when the test says, with what the server held when it was sent. */
function held(server: Server, path: string, answer: () => unknown) {
  let send = () => {}
  server.on('GET', path, () => {
    const then = json(answer())
    return new Promise((resolve) => {
      send = () => resolve(then)
    })
  })
  return () =>
    act(() => {
      send()
      return Promise.resolve()
    })
}

test('a return during a check is looked into once that check is done', async () => {
  const { server, history } = await leftOnSetup()
  const answer = held(server, '/api/setup', () => ({ needed: true }))
  focus()
  await settle()
  // The account is made elsewhere while the first check still waits.
  server.setupNeeded = false
  server.signedIn = true
  server.on('GET', '/api/setup', () => json({ needed: false }))
  focus()
  focus()

  await answer()

  await heading('Libraries')
  expect(history.location.pathname).toBe('/')
})

test.each([
  ['/api/setup', leftOnSetup, 'Libraries'],
  ['/api/me', leftOnLogin, 'Libraries'],
] as const)('a check of %s that is never answered is given up', async (path, leave, then) => {
  const { server } = await leave()
  server.on('GET', path, () => new Promise<Response>(() => {}))
  vi.useFakeTimers()
  focus()
  await act(() => vi.advanceTimersByTimeAsync(CHECK_LIMIT_MS))
  vi.useRealTimers()
  // The request itself is let go of, not only the wait for it.
  expect(server.sent('GET', path).at(-1)?.signal?.aborted).toBe(true)
  server.setupNeeded = false
  server.signedIn = true
  server.on('GET', path, () =>
    json(path === '/api/setup' ? { needed: false } : { username: 'sam' }),
  )

  focus()

  await heading(then)
})
