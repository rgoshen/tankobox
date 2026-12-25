/** A button whose request is on its way keeps the focus, and does nothing if pressed again. */
import { screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'

import { renderApp } from './test/render'
import { heading } from './test/screen'
import { detail, job, json, library, Server } from './test/server'

type User = ReturnType<typeof renderApp>['user']

/** Answers when the test says, with a failure, which leaves the button where it is. */
function held(server: Server, method: string, path: string) {
  let fail = () => {}
  server.on(method, path, () => {
    return new Promise<Response>((resolve) => {
      fail = () => resolve(json({ detail: 'Broken.' }, 500))
    })
  })
  return { fail: () => fail(), sent: () => server.sent(method, path).length }
}

/** Presses the button twice while its request waits. */
async function pressedTwice(user: User, button: HTMLElement, request: ReturnType<typeof held>) {
  await user.click(button)
  await waitFor(() => expect(button).toHaveAttribute('aria-disabled', 'true'))
  // A browser drops the focus of a button that is disabled; jsdom does not.
  expect(button).not.toBeDisabled()
  expect(button).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(request.sent()).toBe(1)
  request.fail()
  await screen.findByRole('alert')
  expect(button).not.toHaveAttribute('aria-disabled', 'true')
}

const button = (name: string) => screen.findByRole('button', { name })

test('creating the account', async () => {
  const server = new Server()
  server.setupNeeded = true
  server.signedIn = false
  const request = held(server, 'POST', '/api/setup')
  const { user } = renderApp('/setup')
  await heading('Create your admin account')
  await user.type(screen.getByLabelText('Setup code'), 'ABCD2345')
  await user.type(screen.getByLabelText('Username'), 'sam')
  await user.type(screen.getByLabelText('Password'), 'not a real password')
  const submit = await button('Create account')

  await pressedTwice(user, submit, request)
  expect(submit).toHaveFocus()
})

test('signing in', async () => {
  const server = new Server()
  server.signedIn = false
  const request = held(server, 'POST', '/api/login')
  const { user } = renderApp('/login')
  await heading('Sign in')
  await user.type(screen.getByLabelText('Username'), 'sam')
  await user.type(screen.getByLabelText('Password'), 'not a real password')

  await pressedTwice(user, await button('Sign in'), request)
  expect(screen.getByLabelText('Password')).toHaveFocus()
})

test('adding a library', async () => {
  const server = new Server()
  const request = held(server, 'POST', '/api/libraries')
  const { user } = renderApp('/add')
  await user.click(await screen.findByRole('button', { name: /On this computer/ }))
  await user.click(await screen.findByRole('option', { name: 'manga' }))
  await user.click(await button('Use “manga”'))
  const submit = await button('Add library')

  await pressedTwice(user, submit, request)
  expect(submit).toHaveFocus()
})

function shelf(changes = {}) {
  const server = new Server()
  server.libraries = [library(changes)]
  return server
}

test.each([
  ['saving a library', 'Edit', 'Save', 'PATCH'],
  ['removing a library', 'Remove', 'Remove library', 'DELETE'],
])('%s', async (_, opens, sends, method) => {
  const request = held(shelf(), method, '/api/libraries/1')
  const { user } = renderApp('/')
  await user.click(await button(opens))
  const submit = within(screen.getByRole('dialog')).getByRole('button', { name: sends })

  await pressedTwice(user, submit, request)
  expect(submit).toHaveFocus()
})

test.each([
  ['Mark as missing', '/api/libraries/1/confirm-missing'],
  ['Check again', '/api/libraries/1/scan'],
])('%s', async (name, path) => {
  const request = held(shelf({ pending_missing: 41 }), 'POST', path)
  const { user } = renderApp('/')
  const pressed = await button(name)

  await pressedTwice(user, pressed, request)
  expect(pressed).toHaveFocus()
})

test('cancelling a scan', async () => {
  const server = shelf()
  server.jobs = [job({ id: 7 })]
  const request = held(server, 'POST', '/api/jobs/7/cancel')
  const { user } = renderApp('/')
  const cancel = await button('Cancel scan')

  await pressedTwice(user, cancel, request)
  expect(cancel).toHaveFocus()
})

test('signing out', async () => {
  const request = held(new Server(), 'POST', '/api/logout')
  const { user } = renderApp('/')
  const out = await button('Sign out')

  await pressedTwice(user, out, request)
  expect(out).toHaveFocus()
})

test('removing a comic', async () => {
  const server = new Server()
  server.libraries = [library()]
  server.on('GET', '/api/comics/1', () => json(detail({ file_status: 'missing' })))
  const request = held(server, 'DELETE', '/api/comics/1')
  const { user } = renderApp('/comics/1')
  await user.click(await button('Remove from Tankobox'))
  const submit = within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove comic' })

  await pressedTwice(user, submit, request)
  expect(submit).toHaveFocus()
})
