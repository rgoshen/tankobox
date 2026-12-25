/** A button whose request is on its way keeps the focus, and does nothing if pressed again. */
import { screen, waitFor } from '@testing-library/react'
import { expect, test } from 'vitest'

import { renderApp } from './test/render'
import { heading } from './test/screen'
import { json, Server } from './test/server'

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

test('signing out', async () => {
  const request = held(new Server(), 'POST', '/api/logout')
  const { user } = renderApp('/')
  const out = await button('Sign out')

  await pressedTwice(user, out, request)
  expect(out).toHaveFocus()
})
