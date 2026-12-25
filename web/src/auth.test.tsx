import { screen, waitFor } from '@testing-library/react'
import { describe, expect, test, vi } from 'vitest'

import { expectNoViolations } from './test/axe'
import { renderApp } from './test/render'
import { heading } from './test/screen'
import { json, Server } from './test/server'

const PASSWORD = 'not a real password'

function needingSetup() {
  const server = new Server()
  server.setupNeeded = true
  server.signedIn = false
  return server
}

function signedOut() {
  const server = new Server()
  server.signedIn = false
  return server
}

async function fillSetup(user: ReturnType<typeof renderApp>['user'], code: string, password: string) {
  await heading('Create your admin account')
  await user.type(screen.getByLabelText('Setup code'), code)
  await user.type(screen.getByLabelText('Username'), 'sam')
  await user.type(screen.getByLabelText('Password'), password)
  await user.click(screen.getByRole('button', { name: 'Create account' }))
}

test('setup asks for the code from the container log and creates the admin', async () => {
  const server = needingSetup()
  const { user, history } = renderApp('/')

  await heading('Create your admin account')
  expect(screen.getByText(/docker logs/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Copy log command' })).toBeInTheDocument()
  await expectNoViolations()
  await fillSetup(user, 'ABCD2345', PASSWORD)

  // After creating the account, the app asks where the library is.
  await heading('Where is your library?')
  expect(history.location.pathname).toBe('/add')
  expect(server.sent('POST', '/api/setup')[0]?.body).toEqual({
    code: 'ABCD2345',
    username: 'sam',
    password: PASSWORD,
  })
})

describe('the setup form', () => {
  test('lets a password manager work', async () => {
    needingSetup()
    renderApp('/setup')
    await heading('Create your admin account')

    expect(screen.getByLabelText('Username')).toHaveAttribute('autocomplete', 'username')
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'new-password')
  })

  test('shows the password rule beside the field, and sends nothing', async () => {
    const server = needingSetup()
    const { user } = renderApp('/setup')

    await fillSetup(user, 'ABCD2345', 'short')

    const password = screen.getByLabelText('Password')
    expect(password).toHaveAttribute('aria-invalid', 'true')
    expect(password).toHaveAccessibleDescription(/at least 12 characters/)
    expect(password).toHaveFocus()
    expect(server.sent('POST', '/api/setup')).toHaveLength(0)
    await expectNoViolations()
  })

  test('asks for what is missing', async () => {
    needingSetup()
    const { user } = renderApp('/setup')
    await heading('Create your admin account')

    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(screen.getByLabelText('Setup code')).toHaveFocus()
    expect(screen.getByLabelText('Setup code')).toHaveAccessibleDescription(/Enter the setup code/)
    expect(screen.getByLabelText('Username')).toHaveAccessibleDescription(/Enter a username/)
  })

  test('shows a wrong code beside the code', async () => {
    const server = needingSetup()
    server.on('POST', '/api/setup', () => json({ detail: 'That setup code is not right.' }, 403))
    const { user } = renderApp('/setup')

    await fillSetup(user, 'WRONG234', PASSWORD)

    await waitFor(() =>
      expect(screen.getByLabelText('Setup code')).toHaveAccessibleDescription(
        /That setup code is not right/,
      ),
    )
  })

  test('does not blame the code when the request itself was refused', async () => {
    const server = needingSetup()
    server.on('POST', '/api/setup', () =>
      json({ detail: 'This request did not come from Tankobox.' }, 403),
    )
    const { user } = renderApp('/setup')

    await fillSetup(user, 'ABCD2345', PASSWORD)

    expect(await screen.findByRole('alert')).toHaveTextContent('refused this request')
    expect(screen.getByLabelText('Setup code')).not.toHaveAttribute('aria-invalid', 'true')
  })

  test('shows a field the server refuses beside that field', async () => {
    const server = needingSetup()
    server.on('POST', '/api/setup', () =>
      json({ detail: 'body.username: String should have at most 64 characters' }, 422),
    )
    const { user } = renderApp('/setup')

    await fillSetup(user, 'ABCD2345', PASSWORD)

    await waitFor(() =>
      expect(screen.getByLabelText('Username')).toHaveAccessibleDescription(/1 to 64 characters/),
    )
  })

  test('goes to login when setup has already been done', async () => {
    signedOut()
    renderApp('/setup')
    await heading('Sign in')
  })

  test('goes to login when someone else has just finished setup', async () => {
    const server = needingSetup()
    server.on('POST', '/api/setup', () => {
      server.setupNeeded = false
      return json({ detail: 'Setup has already been done.' }, 409)
    })
    const { user } = renderApp('/setup')

    await fillSetup(user, 'ABCD2345', PASSWORD)

    await heading('Sign in')
  })

  test('warns about plain HTTP when the page is not secure', async () => {
    needingSetup()
    vi.stubGlobal('isSecureContext', false)
    renderApp('/setup')

    await heading('Create your admin account')
    expect(screen.getByText(/not encrypted/)).toBeInTheDocument()
  })

  test('says nothing about HTTP on a secure page', async () => {
    needingSetup()
    vi.stubGlobal('isSecureContext', true)
    renderApp('/setup')

    await heading('Create your admin account')
    expect(screen.queryByText(/not encrypted/)).not.toBeInTheDocument()
  })
})

async function signIn(user: ReturnType<typeof renderApp>['user']) {
  await heading('Sign in')
  await user.type(screen.getByLabelText('Username'), 'sam')
  await user.type(screen.getByLabelText('Password'), PASSWORD)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
}

test('a signed-out browser goes to login and then back where it was', async () => {
  signedOut()
  const { user, history } = renderApp('/?view=1')

  await heading('Sign in')
  expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password')
  await expectNoViolations()
  await signIn(user)

  await heading('Libraries')
  expect(history.location.href).toBe('/?view=1')
})

test('signing in never leaves the app', async () => {
  signedOut()
  const { user, history } = renderApp('/login?from=%2F%2Felsewhere.example%2F')

  await signIn(user)

  await heading('Libraries')
  expect(history.location.href).toBe('/')
})

const FULL = { detail: "The disk holding Tankobox's settings is full.", code: 'disk_full' }

test('a full disk is said to be one when signing in', async () => {
  const server = signedOut()
  server.on('POST', '/api/login', () => json(FULL, 507))
  const { user } = renderApp('/login')

  await signIn(user)

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'The disk holding Tankobox’s settings is full.',
  )
})

test('a wrong password says so and stays on login', async () => {
  const server = signedOut()
  server.on('POST', '/api/login', () => json({ detail: 'Wrong username or password.' }, 401))
  const { user, history } = renderApp('/login')

  await signIn(user)

  expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.')
  // Ready to be typed again.
  expect(screen.getByLabelText('Password')).toHaveFocus()
  expect(history.location.pathname).toBe('/login')
})

test('signing out goes to login', async () => {
  const server = new Server()
  const { user, history } = renderApp('/')
  await heading('Libraries')

  await user.click(screen.getByRole('button', { name: 'Sign out' }))

  await heading('Sign in')
  expect(history.location.href).toBe('/login')
  expect(server.sent('POST', '/api/logout')).toHaveLength(1)
})

test('a server that can’t be reached says so, and can be tried again', async () => {
  vi.stubGlobal('fetch', () => Promise.reject(new TypeError('down')))
  const { user } = renderApp('/')

  expect(await screen.findByRole('alert')).toHaveTextContent('can’t be reached')
  new Server()
  await user.click(screen.getByRole('button', { name: 'Try again' }))

  await heading('Libraries')
})

test('an address the app does not have says so', async () => {
  new Server()
  renderApp('/nothing-here')

  await heading('Page not found')
})

test('the command for a forgotten password can be copied', async () => {
  new Server().signedIn = false
  renderApp('/login')

  await heading('Sign in')
  expect(screen.getByText(/container isn’t named tankobox/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Copy reset command', hidden: true })).toBeInTheDocument()
})

test.each([
  ['/setup', 'Create your admin account', ['Setup code', 'Username', 'Password']],
  ['/login', 'Sign in', ['Username', 'Password']],
] as const)('%s says that its fields are required', async (at, title, labels) => {
  const server = new Server()
  server.setupNeeded = at === '/setup'
  server.signedIn = false
  renderApp(at)
  await heading(title)

  for (const label of labels) expect(screen.getByLabelText(label)).toBeRequired()
  expect(screen.getByText('All fields are required.')).toBeInTheDocument()
})

test.each(['/setup', '/login'])('the username on %s is not corrected', async (at) => {
  const server = new Server()
  server.setupNeeded = at === '/setup'
  server.signedIn = false
  renderApp(at)

  const username = await screen.findByLabelText('Username')

  expect(username).toHaveAttribute('autocapitalize', 'none')
  expect(username).toHaveAttribute('autocorrect', 'off')
  expect(username).toHaveAttribute('spellcheck', 'false')
})
