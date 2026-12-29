import { act, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'

import type { components } from './api-types'
import { expectNoViolations } from './test/axe'
import { renderApp } from './test/render'
import { job, json, library, Server } from './test/server'

type FolderCheck = components['schemas']['FolderCheck']

function check(changes: Partial<FolderCheck> = {}): FolderCheck {
  return {
    id: 7,
    path: 'manga',
    total: 12,
    found: 12,
    missing: 0,
    new_files: 0,
    usable: true,
    looking: 'no',
    looked_at: 0,
    to_look_at: 0,
    ...changes,
  }
}

function withLibrary(changes: Parameters<typeof library>[0] = {}) {
  const server = new Server()
  server.libraries = [library(changes)]
  return server
}

function card(name: string) {
  return screen.findByRole('article', { name })
}

function answers(server: Server, result: FolderCheck) {
  server.on('POST', '/api/libraries/1/folder-check', () => json(result))
}

async function openFromEdit(user: ReturnType<typeof renderApp>['user']) {
  await user.click(await screen.findByRole('button', { name: 'Edit' }))
  await user.click(screen.getByRole('button', { name: 'Change folder…' }))
  return screen.findByRole('dialog', { name: 'Change folder of “Shelf”' })
}

async function chooseManga(user: ReturnType<typeof renderApp>['user']) {
  await user.click(await screen.findByRole('option', { name: 'manga' }))
  await user.click(screen.getByRole('button', { name: 'Use “manga”' }))
}

test('Edit offers to change the folder, and closes without saving', async () => {
  const server = withLibrary()
  answers(server, check())
  const { user } = renderApp('/')
  expect(screen.queryByRole('button', { name: 'Has its folder moved?' })).not.toBeInTheDocument()

  const dialog = await openFromEdit(user)

  expect(screen.queryByRole('dialog', { name: 'Edit “Shelf”' })).not.toBeInTheDocument()
  expect(server.sent('PATCH', '/api/libraries/1')).toHaveLength(0)
  expect(await within(dialog).findByRole('listbox')).toBeInTheDocument()
  await expectNoViolations()
})

test('an offline card offers to move the library to its folder', async () => {
  const server = withLibrary({ status: 'offline' })
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Has its folder moved?' }))

  await screen.findByRole('dialog', { name: 'Change folder of “Shelf”' })
  expect(server.sent('POST', '/api/libraries/1/folder-check')).toHaveLength(0)
  await expectNoViolations()
})

test('all found: the numbers, and the switch', async () => {
  const server = withLibrary()
  answers(server, check())
  server.on('PUT', '/api/libraries/1/folder', () => {
    server.libraries = [library({ path: 'manga' })]
    return json(server.libraries[0])
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  const heading = await within(dialog).findByRole('heading', {
    name: '12 of 12 comics found here.',
  })
  await waitFor(() => expect(heading).toHaveFocus())
  expect(dialog).toHaveTextContent('Now: comics')
  expect(dialog).toHaveTextContent('New: manga')
  expect(within(dialog).getByRole('button', { name: 'Use this folder' })).toBeInTheDocument()
  expect(dialog).not.toHaveTextContent('not found')
  expect(dialog).not.toHaveTextContent('will be added')
  await expectNoViolations()

  await user.click(within(dialog).getByRole('button', { name: 'Use this folder' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('PUT', '/api/libraries/1/folder')[0]?.body).toEqual({ check_id: 7 })
  await waitFor(() =>
    expect(screen.getByRole('article', { name: 'Shelf' })).toHaveTextContent('in manga'),
  )
})

test('some found: what is missing keeps its progress, and new files are said', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3, new_files: 2 }))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  expect(
    await within(dialog).findByRole('heading', { name: '9 of 12 comics found here.' }),
  ).toBeInTheDocument()
  expect(dialog).toHaveTextContent('3 not found: they keep their progress and show as missing.')
  expect(dialog).toHaveTextContent('2 files here are new and will be added.')
  expect(within(dialog).getByRole('button', { name: 'Use this folder' })).toBeInTheDocument()
  await expectNoViolations()
})

test('one of each number is said in the singular', async () => {
  const server = withLibrary()
  answers(server, check({ found: 11, missing: 1, new_files: 1 }))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  expect(dialog).toHaveTextContent('11 of 12 comics found here.')
  expect(dialog).toHaveTextContent('1 not found: it keeps its progress and shows as missing.')
  expect(dialog).toHaveTextContent('1 file here is new and will be added.')
  await expectNoViolations()
})

test('none found: says so, and offers no switch', async () => {
  const server = withLibrary()
  answers(server, check({ found: 0, missing: 12, usable: false }))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  expect(
    await within(dialog).findByRole('heading', {
      name: 'None of this library’s comics were found here. Choose another folder.',
    }),
  ).toBeInTheDocument()
  expect(within(dialog).queryByRole('button', { name: 'Use this folder' })).not.toBeInTheDocument()
  await expectNoViolations()

  await user.click(within(dialog).getByRole('button', { name: 'Choose another folder' }))
  expect(await within(dialog).findByRole('listbox')).toBeInTheDocument()
})

test('an outdated check is made again by itself, and its message stays above the new numbers', async () => {
  const server = withLibrary()
  let checks = 0
  server.on('POST', '/api/libraries/1/folder-check', () => {
    checks++
    return json(check(checks === 1 ? {} : { id: 8, found: 10, missing: 2 }))
  })
  let puts = 0
  server.on('PUT', '/api/libraries/1/folder', () => {
    puts++
    if (puts === 1) {
      return json(
        {
          detail: 'The library or the check has changed. Look at the new numbers.',
          code: 'check_outdated',
        },
        409,
      )
    }
    server.libraries = [library({ path: 'manga' })]
    return json(server.libraries[0])
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await within(dialog).findByRole('heading', { name: '12 of 12 comics found here.' })

  await user.click(within(dialog).getByRole('button', { name: 'Use this folder' }))

  const fresh = await within(dialog).findByRole('heading', {
    name: '10 of 12 comics found here.',
  })
  expect(checks).toBe(2)
  const message = within(dialog).getByText(
    'The library or the check has changed. Look at the new numbers.',
  )
  expect(message.compareDocumentPosition(fresh) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(dialog).toHaveTextContent('2 not found: they keep their progress and show as missing.')
  await expectNoViolations()

  await user.click(within(dialog).getByRole('button', { name: 'Use this folder' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('PUT', '/api/libraries/1/folder')[1]?.body).toEqual({ check_id: 8 })
})

test('a folder that is refused shows the server’s words', async () => {
  const server = withLibrary()
  const reason = 'That folder overlaps the library “Shelf”. Libraries can’t share folders.'
  server.on('POST', '/api/libraries/1/folder-check', () => json({ detail: reason }, 409))
  const { user } = renderApp('/')

  await openFromEdit(user)
  await chooseManga(user)

  expect(await screen.findByRole('alert')).toHaveTextContent(reason)
  expect(await screen.findByRole('listbox')).toBeInTheDocument()
  await expectNoViolations()
})

test('a check that fails by itself after an outdated one keeps the message', async () => {
  const server = withLibrary()
  let checks = 0
  server.on('POST', '/api/libraries/1/folder-check', () => {
    checks++
    return checks === 1 ? json(check()) : json({ detail: 'That folder does not exist.' }, 422)
  })
  server.on('PUT', '/api/libraries/1/folder', () =>
    json(
      {
        detail: 'The library or the check has changed. Look at the new numbers.',
        code: 'check_outdated',
      },
      409,
    ),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(within(dialog).getByRole('button', { name: 'Use this folder' }))

  expect(
    await screen.findByText('The library or the check has changed. Look at the new numbers.'),
  ).toBeInTheDocument()
  expect(screen.getByText('That folder does not exist.')).toBeInTheDocument()
  expect(await within(dialog).findByRole('listbox')).toBeInTheDocument()
})

test('a library with no comics says so, whatever the folder holds', async () => {
  const server = withLibrary({ comic_count: 0 })
  server.on('POST', '/api/libraries/1/folder-check', () =>
    json(check({ total: 0, found: 0, missing: 0, new_files: 3, usable: true })),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  expect(
    await within(dialog).findByRole('heading', { name: 'This library has no comics yet.' }),
  ).toBeInTheDocument()
  expect(dialog).toHaveTextContent('3 files here are new and will be added.')
  await expectNoViolations()
})

test('a switch that is on its way still refreshes the card when it lands', async () => {
  const server = withLibrary()
  answers(server, check())
  server.jobs = [job({ id: 9, state: 'done' })]
  let release: (response: Response) => void = () => {}
  server.on(
    'PUT',
    '/api/libraries/1/folder',
    () => new Promise<Response>((resolve) => { release = resolve }),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(within(dialog).getByRole('button', { name: 'Use this folder' }))

  // While the switch is on its way the other buttons say they cannot be pressed.
  await waitFor(() =>
    expect(
      within(dialog).getByRole('button', { name: 'Choose another folder' }),
    ).toHaveAttribute('aria-disabled', 'true'),
  )
  // The browser's Escape closes the window even now; jsdom has no Escape, so the
  // dialog is closed as the browser would close it.
  const element = screen.getByRole<HTMLDialogElement>('dialog')
  act(() => element.close())
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

  server.libraries = [library({ path: 'manga' })]
  release(json({ job_id: 9 }, 200))

  // The card hears of the switch and of the scan it queued, however late both land.
  await waitFor(() =>
    expect(screen.getByRole('article', { name: 'Shelf' })).toHaveTextContent('in manga'),
  )
  await waitFor(() =>
    expect(
      within(screen.getByRole('article', { name: 'Shelf' })).getByRole('status'),
    ).toHaveTextContent('Scan of Shelf finished.'),
  )
})

test('the window has a way out while the folder is being checked', async () => {
  const server = withLibrary()
  let release: (response: Response) => void = () => {}
  server.on(
    'POST',
    '/api/libraries/1/folder-check',
    () => new Promise<Response>((resolve) => { release = resolve }),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  expect(within(dialog).getByRole('status')).toHaveTextContent('Checking the folder…')
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  release(json(check(), 201))
})

test('cancel from Edit leaves the focus on the card', async () => {
  const server = withLibrary()
  answers(server, check())
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  const shelf = await card('Shelf')
  expect(within(shelf).getByRole('heading', { name: 'Shelf' })).toHaveFocus()
})

test('cancel from the card leaves the focus where the browser puts it', async () => {
  withLibrary({ status: 'offline' })
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Has its folder moved?' }))
  const dialog = await screen.findByRole('dialog', { name: 'Change folder of “Shelf”' })
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  const shelf = await card('Shelf')
  expect(within(shelf).getByRole('heading', { name: 'Shelf' })).not.toHaveFocus()
})

test('Cancel sends nothing', async () => {
  const server = withLibrary()
  answers(server, check())
  server.on('PUT', '/api/libraries/1/folder', () => json(library({ path: 'manga' })))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('POST', '/api/libraries/1/folder-check')).toHaveLength(0)
  expect(server.sent('PUT', '/api/libraries/1/folder')).toHaveLength(0)

  // And from the answer, Cancel switches nothing.
  const again = await openFromEdit(user)
  await chooseManga(user)
  await within(again).findByRole('heading', { name: '12 of 12 comics found here.' })
  await user.click(within(again).getByRole('button', { name: 'Cancel' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('PUT', '/api/libraries/1/folder')).toHaveLength(0)
})
