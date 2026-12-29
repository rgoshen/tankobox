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

test('the button to look inside is drawn when comics are not found', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3, new_files: 2 }))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  await within(dialog).findByRole('heading', { name: '9 of 12 comics found here.' })
  expect(
    within(dialog).getByRole('button', { name: 'Look inside the files' }),
  ).toBeInTheDocument()
  await expectNoViolations()
})

test('the button is not drawn when every comic is found', async () => {
  const server = withLibrary()
  answers(server, check())
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  await within(dialog).findByRole('heading', { name: '12 of 12 comics found here.' })
  expect(
    within(dialog).queryByRole('button', { name: 'Look inside the files' }),
  ).not.toBeInTheDocument()
  await expectNoViolations()
})

test('a failed look says so, and offers the button again', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3, looking: 'failed' }))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)

  expect(
    await within(dialog).findByText('The folder could not be read to the end. Try again.'),
  ).toBeInTheDocument()
  // The words belong to the heading, so a screen reader hears them with it.
  const heading = within(dialog).getByRole('heading', { name: '9 of 12 comics found here.' })
  const described = heading.getAttribute('aria-describedby')
  expect(described).not.toBeNull()
  expect(document.getElementById(described ?? '')).toHaveTextContent(
    'The folder could not be read to the end. Try again.',
  )
  expect(
    within(dialog).getByRole('button', { name: 'Look inside the files' }),
  ).toBeInTheDocument()
  await expectNoViolations()
})

test('looking inside is asked for, and the window says it can take a while', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', looked_at: 2, to_look_at: 5 })),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))

  // The progress is announced at the start and the end, not for each file: the
  // numbers of where it has got are said, but they are not in the live region.
  expect(within(dialog).getByRole('status')).toHaveTextContent('Looking inside the files…')
  expect(within(dialog).getByRole('status')).not.toHaveTextContent('of 5')
  expect(within(dialog).getByText('Looking inside 2 of 5 files…')).toBeInTheDocument()
  expect(
    within(dialog).getByText(
      'This can take a while. You can close this window: the result will be here.',
    ),
  ).toBeInTheDocument()
  // The folder can still be changed while the look runs.
  expect(
    within(dialog).getByRole('button', { name: 'Choose another folder' }),
  ).toBeInTheDocument()
  expect(server.sent('POST', '/api/libraries/1/folder-check/look-inside')[0]?.body).toEqual({
    check_id: 7,
  })
  await expectNoViolations()
})

test('while it runs the check is asked for each second, until the result is there', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', looked_at: 0, to_look_at: 3 })),
  )
  let asks = 0
  server.on('GET', '/api/libraries/1/folder-check', () => {
    asks++
    if (asks === 1) return json(null) // the window opening: no stored check
    if (asks === 2)
      return json(
        check({ found: 9, missing: 3, looking: 'running', looked_at: 1, to_look_at: 3 }),
      )
    if (asks === 3)
      return json(
        check({ found: 9, missing: 3, looking: 'running', looked_at: 2, to_look_at: 3 }),
      )
    return json(
      check({ found: 12, missing: 0, new_files: 0, looking: 'done', looked_at: 3, to_look_at: 3 }),
    )
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))

  await within(dialog).findByText('Looking inside 1 of 3 files…', {}, { timeout: 8000 })
  await within(dialog).findByText('Looking inside 2 of 3 files…', {}, { timeout: 8000 })
  await within(dialog).findByRole(
    'heading',
    { name: '12 of 12 comics found here.' },
    { timeout: 8000 },
  )
  expect(asks).toBeGreaterThanOrEqual(4)
  await expectNoViolations()
}, 20_000)

test('closing while it runs, and opening again, shows the result', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', looked_at: 0, to_look_at: 3 })),
  )
  let asks = 0
  server.on('GET', '/api/libraries/1/folder-check', () => {
    asks++
    return asks === 1
      ? json(null) // the window opening: no stored check
      : json(
          check({ found: 9, missing: 3, looking: 'running', looked_at: 1, to_look_at: 3 }),
        )
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))
  await within(dialog).findByRole('status')

  // Closing does not stop the job: the result will be here.
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  const asked = server.sent('GET', '/api/libraries/1/folder-check').length
  await new Promise((resolve) => setTimeout(resolve, 1500))
  // And it is only asked for while the window is open.
  expect(server.sent('GET', '/api/libraries/1/folder-check')).toHaveLength(asked)

  const again = await openFromEdit(user)
  // The window opens at the result under way, not the picker.
  await within(again).findByRole('status')
  expect(within(again).queryByRole('listbox')).not.toBeInTheDocument()
  await expectNoViolations()
}, 20_000)

test('opening at a stored result that is done', async () => {
  const server = withLibrary()
  server.on('GET', '/api/libraries/1/folder-check', () =>
    json(
      check({ found: 12, missing: 0, looking: 'done', looked_at: 12, to_look_at: 12 }),
    ),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)

  const heading = await within(dialog).findByRole('heading', {
    name: '12 of 12 comics found here.',
  })
  expect(within(dialog).queryByRole('listbox')).not.toBeInTheDocument()
  await waitFor(() => expect(heading).toHaveFocus())
  await expectNoViolations()
})

test('the window opens at the picker when the stored check has not looked', async () => {
  const server = withLibrary()
  server.on('GET', '/api/libraries/1/folder-check', () => json(check({ looking: 'no' })))
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)

  expect(await within(dialog).findByRole('listbox')).toBeInTheDocument()
  await expectNoViolations()
})

test('none found after looking offers only another folder', async () => {
  const server = withLibrary()
  answers(server, check({ found: 0, missing: 12, usable: false }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 0, missing: 12, usable: false, looking: 'running', to_look_at: 4 })),
  )
  let asks = 0
  server.on('GET', '/api/libraries/1/folder-check', () => {
    asks++
    return asks === 1
      ? json(null)
      : json(
          check({
            found: 0,
            missing: 12,
            usable: false,
            looking: 'done',
            looked_at: 4,
            to_look_at: 4,
          }),
        )
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))

  const heading = await within(dialog).findByRole(
    'heading',
    {
      name: 'None of this library’s comics are in this folder, also by their pages. Choose another folder.',
    },
    { timeout: 8000 },
  )
  expect(heading).toBeInTheDocument()
  expect(
    within(dialog).queryByRole('button', { name: 'Use this folder' }),
  ).not.toBeInTheDocument()
  await expectNoViolations()

  await user.click(within(dialog).getByRole('button', { name: 'Choose another folder' }))
  expect(await within(dialog).findByRole('listbox')).toBeInTheDocument()
}, 20_000)

test('the running view offers a way out and the switch', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', to_look_at: 3 })),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))
  await within(dialog).findByRole('status')

  // The folder can still be changed while the look runs: a new check cancels it.
  expect(within(dialog).getByRole('button', { name: 'Use this folder' })).toBeInTheDocument()
  await user.click(within(dialog).getByRole('button', { name: 'Choose another folder' }))
  expect(await within(dialog).findByRole('listbox')).toBeInTheDocument()
  await expectNoViolations()
})

test('a look that finds the check outdated makes it again by itself', async () => {
  const server = withLibrary()
  let checks = 0
  server.on('POST', '/api/libraries/1/folder-check', () => {
    checks++
    return json(check(checks === 1 ? { found: 11, missing: 1 } : { id: 8, found: 10, missing: 2 }))
  })
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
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
  await within(dialog).findByRole('heading', { name: '11 of 12 comics found here.' })
  await user.click(within(dialog).getByRole('button', { name: 'Look inside the files' }))

  // As for a refused switch: the message stays above the new numbers.
  expect(
    await within(dialog).findByRole('heading', { name: '10 of 12 comics found here.' }),
  ).toBeInTheDocument()
  expect(checks).toBe(2)
  expect(
    within(dialog).getByText('The library or the check has changed. Look at the new numbers.'),
  ).toBeInTheDocument()
  await expectNoViolations()
})

test('an old note does not stand above the result of a look that worked', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  let looks = 0
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () => {
    looks++
    return looks === 1
      ? json({ detail: 'The server could not be reached.' }, 500)
      : json(check({ found: 9, missing: 3, looking: 'running', to_look_at: 3 }))
  })
  let asks = 0
  server.on('GET', '/api/libraries/1/folder-check', () => {
    asks++
    return asks === 1
      ? json(null)
      : json(check({ found: 12, missing: 0, looking: 'done', looked_at: 3, to_look_at: 3 }))
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent(
    'Something went wrong. Try again; if it keeps happening, check the Tankobox log.',
  )

  await user.click(within(dialog).getByRole('button', { name: 'Look inside the files' }))
  await within(dialog).findByRole(
    'heading',
    { name: '12 of 12 comics found here.' },
    { timeout: 8000 },
  )
  expect(within(dialog).queryByRole('alert')).not.toBeInTheDocument()
  await expectNoViolations()
}, 20_000)

test('a late answer cannot pull the person back into the look', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', to_look_at: 3 })),
  )
  let asks = 0
  let release: (response: Response) => void = () => {}
  server.on('GET', '/api/libraries/1/folder-check', () => {
    asks++
    if (asks === 1) return json(null)
    return new Promise<Response>((resolve) => {
      release = resolve
    })
  })
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))
  await within(dialog).findByRole('status')

  // The poll is under way when the person chooses another folder.
  await waitFor(() => expect(asks).toBe(2), { timeout: 8000 })
  await user.click(within(dialog).getByRole('button', { name: 'Choose another folder' }))
  const picker = await within(dialog).findByRole('listbox')

  // The late answer lands after: the window stays where the person is.
  release(json(check({ found: 9, missing: 3, looking: 'running', to_look_at: 3 })))
  await act(() => Promise.resolve())
  expect(within(dialog).getByRole('listbox')).toBe(picker)
  expect(within(dialog).queryByText('Looking inside the files…')).not.toBeInTheDocument()
  await expectNoViolations()
}, 20_000)

test('choose another folder cannot be undone by the look on its way', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  let release: (response: Response) => void = () => {}
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    new Promise<Response>((resolve) => {
      release = resolve
    }),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))

  // The look is under way: the way out cannot take them elsewhere yet.
  const another = within(dialog).getByRole('button', { name: 'Choose another folder' })
  await waitFor(() => expect(another).toHaveAttribute('aria-disabled', 'true'))
  await user.click(another)
  expect(within(dialog).queryByRole('listbox')).not.toBeInTheDocument()

  release(json(check({ found: 9, missing: 3, looking: 'running', to_look_at: 3 })))
  await within(dialog).findByRole('status')
  await expectNoViolations()
})

test('the window does not say 0 of 0 while the job has no number', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', looked_at: 0, to_look_at: 0 })),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))

  expect(await within(dialog).findByRole('status')).toHaveTextContent(
    'Looking inside the files…',
  )
  expect(within(dialog).queryByText(/Looking inside \d+ of \d+ files/)).not.toBeInTheDocument()
  await expectNoViolations()
})

test('the keyboard follows the look into its view', async () => {
  const server = withLibrary()
  answers(server, check({ found: 9, missing: 3 }))
  server.on('POST', '/api/libraries/1/folder-check/look-inside', () =>
    json(check({ found: 9, missing: 3, looking: 'running', to_look_at: 3 })),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)
  await chooseManga(user)
  await user.click(await within(dialog).findByRole('button', { name: 'Look inside the files' }))

  // The pressed button goes away; the first line of the running view takes the
  // focus, so the keyboard is not left on the page's body.
  const status = await within(dialog).findByRole('status')
  await waitFor(() => expect(status).toHaveFocus())
  await expectNoViolations()
})

test('the picker is not pulled out from under someone using it', async () => {
  const server = withLibrary()
  let release: (response: Response) => void = () => {}
  server.on('GET', '/api/libraries/1/folder-check', () =>
    new Promise<Response>((resolve) => {
      release = resolve
    }),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)

  // The person is already in a folder when the slow answer lands.
  await user.click(await within(dialog).findByRole('option', { name: 'manga' }))
  await waitFor(() =>
    expect(within(dialog).queryByRole('option', { name: 'manga' })).not.toBeInTheDocument(),
  )
  release(json(check({ found: 12, missing: 0, looking: 'done' })))
  await act(() => Promise.resolve())

  expect(
    within(dialog).queryByRole('heading', { name: '12 of 12 comics found here.' }),
  ).not.toBeInTheDocument()
  expect(within(dialog).getByRole('listbox')).toBeInTheDocument()
  await expectNoViolations()
})

test('the window opens at a look that failed', async () => {
  const server = withLibrary()
  server.on('GET', '/api/libraries/1/folder-check', () =>
    json(check({ found: 9, missing: 3, looking: 'failed' })),
  )
  const { user } = renderApp('/')

  const dialog = await openFromEdit(user)

  expect(
    await within(dialog).findByText('The folder could not be read to the end. Try again.'),
  ).toBeInTheDocument()
  expect(
    within(dialog).getByRole('button', { name: 'Look inside the files' }),
  ).toBeInTheDocument()
  expect(within(dialog).queryByRole('listbox')).not.toBeInTheDocument()
  await expectNoViolations()
})
