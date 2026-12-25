import { act, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'

import { expectNoViolations } from './test/axe'
import { FakeEventSource } from './test/events'
import { renderApp } from './test/render'
import { heading } from './test/screen'
import { job, json, library, Server } from './test/server'

function card(name: string) {
  return screen.findByRole('article', { name })
}

function withLibrary(changes: Parameters<typeof library>[0] = {}) {
  const server = new Server()
  server.libraries = [library(changes)]
  return server
}

async function stream() {
  await waitFor(() => expect(FakeEventSource.open).toHaveLength(1))
  return FakeEventSource.open[0]!
}

test('a library shows its folder, type and number of comics', async () => {
  withLibrary({ type: 'manga', path: 'manga/漫画', comic_count: 1 })
  renderApp('/')

  const shelf = await card('Shelf')
  expect(shelf).toHaveTextContent('Manga, read right to left')
  expect(shelf).toHaveTextContent('1 comic in manga/漫画')
  await expectNoViolations()
})

test('a library of the whole libraries folder says so', async () => {
  const server = new Server()
  server.libraries = [library({ name: 'Everything', path: '', comic_count: 12 })]
  renderApp('/')

  const card = await screen.findByRole('article', { name: 'Everything' })
  expect(card).toHaveTextContent('12 comics in the libraries folder')
})

test('with no libraries, offers to add one', async () => {
  new Server()
  const { user } = renderApp('/')

  await screen.findByText('You have no libraries yet.')
  await expectNoViolations()
  await user.click(screen.getByRole('link', { name: 'Add a library' }))

  await heading('Where is your library?')
})

test('read-only library shows the reason', async () => {
  withLibrary({ writable: false, writable_reason: 'The folder is read-only.' })
  renderApp('/')

  expect(await card('Shelf')).toHaveTextContent('Read-only. The folder is read-only.')
})

test('offline library shows a banner and keeps its comics visible', async () => {
  withLibrary({ status: 'offline', comic_count: 312 })
  renderApp('/')

  const shelf = await card('Shelf')
  expect(shelf).toHaveTextContent('This library is offline')
  expect(shelf).toHaveTextContent('312 comics')
  await expectNoViolations()
})

test('mass disappearance asks before marking comics missing', async () => {
  const server = withLibrary({ pending_missing: 41 })
  server.on('POST', '/api/libraries/1/confirm-missing', () => json({ job_id: 5 }, 202))
  const { user } = renderApp('/')

  const shelf = await card('Shelf')
  expect(shelf).toHaveTextContent('41 comics are no longer in their folders')
  const mark = within(shelf).getByRole('button', { name: 'Mark as missing' })
  expect(mark).toHaveAccessibleDescription(/reading progress/)
  expect(within(shelf).getByRole('button', { name: 'Check again' })).toHaveAccessibleDescription(
    /reconnect/,
  )
  await expectNoViolations()
  expect(server.sent('POST', '/api/libraries/1/confirm-missing')).toHaveLength(0)

  await user.click(mark)

  expect(server.sent('POST', '/api/libraries/1/confirm-missing')).toHaveLength(1)
})

test('scan progress is announced to screen readers, but not every tick', async () => {
  const server = withLibrary()
  renderApp('/')
  const status = within(await card('Shelf')).getByRole('status')
  const source = await stream()

  act(() => source.send('job', job({ done: 30, total: 100, message: 'Reading comics' })))
  await waitFor(() => expect(status).toHaveTextContent('Scanning Shelf: 25% done.'))
  await expectNoViolations()

  // Another tick within the same quarter says nothing new.
  act(() => source.send('job', job({ done: 31, total: 100, message: 'Reading comics' })))
  await screen.findByText('31 of 100')
  expect(status).toHaveTextContent('Scanning Shelf: 25% done.')

  server.jobs = [job({ state: 'done', done: 100, total: 100 })]
  act(() => source.send('job', server.jobs[0]))
  await waitFor(() => expect(status).toHaveTextContent('Scan of Shelf finished.'))
})

test('a scan that ended before the page opened is not announced', async () => {
  const server = withLibrary()
  server.jobs = [job({ state: 'done' })]
  renderApp('/')

  const shelf = await card('Shelf')
  await within(shelf).findByText('The last scan finished.')
  expect(within(shelf).getByRole('status')).toBeEmptyDOMElement()
})

test('a scan that can’t start on a full disk says why', async () => {
  const server = withLibrary()
  server.on('POST', '/api/libraries/1/scan', () => json({ detail: '', code: 'disk_full' }, 507))
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Scan now' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'The disk holding Tankobox’s settings is full.',
  )
})

test('a scan asked for is announced, however fast it ends', async () => {
  const server = withLibrary()
  server.on('POST', '/api/libraries/1/scan', () => {
    server.jobs = [job({ id: 4, state: 'done' })]
    return json({ job_id: 4 }, 202)
  })
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Scan now' }))

  const status = within(await card('Shelf')).getByRole('status')
  await waitFor(() => expect(status).toHaveTextContent('Scan of Shelf finished.'))
})

test('a running scan can be cancelled, and no second one started', async () => {
  const server = withLibrary()
  server.jobs = [job({ id: 7 })]
  server.on('POST', '/api/jobs/7/cancel', () => new Response(null, { status: 204 }))
  const { user } = renderApp('/')

  const cancel = await screen.findByRole('button', { name: 'Cancel scan' })
  expect(screen.getByRole('button', { name: 'Scan now' })).toHaveAttribute('aria-disabled', 'true')
  await user.click(cancel)

  expect(server.sent('POST', '/api/jobs/7/cancel')).toHaveLength(1)
})

test('cancelling a scan that has just ended says so', async () => {
  const server = withLibrary()
  server.jobs = [job({ id: 7 })]
  server.on('POST', '/api/jobs/7/cancel', () =>
    json({ detail: 'That job has already ended.', code: 'job_not_cancellable' }, 409),
  )
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Cancel scan' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('That scan had already ended.')
})

test('the last scan lists what it could not read, and why', async () => {
  const server = withLibrary()
  server.jobs = [
    job({
      id: 9,
      state: 'done_with_errors',
      failure_count: 2,
      failures: [{ item: 'a/broken.cbz', reason: 'it is cut off, perhaps not fully copied' }],
    }),
    job({ id: 3, state: 'done_with_errors', failures: [{ item: 'old.cbz', reason: 'old' }] }),
  ]
  renderApp('/')

  const shelf = await card('Shelf')
  await within(shelf).findByText('2 items could not be read')
  expect(shelf).toHaveTextContent('a/broken.cbz')
  expect(shelf).toHaveTextContent('perhaps not fully copied')
  expect(shelf).toHaveTextContent('1 more not shown')
  expect(shelf).not.toHaveTextContent('old.cbz')
  await expectNoViolations()
})

test('a card keeps its scan however many other jobs follow', async () => {
  const server = withLibrary()
  server.jobs = [
    job({ id: 1 }),
    ...Array.from({ length: 125 }, (_, n) => job({ id: n + 2, kind: 'cover', state: 'done' })),
    ...Array.from({ length: 105 }, (_, n) => job({ id: n + 200, library_id: 2 })),
  ]
  renderApp('/')

  const shelf = await card('Shelf')

  expect(await within(shelf).findByRole('button', { name: 'Cancel scan' })).toBeInTheDocument()
  expect(within(shelf).getByRole('button', { name: 'Scan now' })).toHaveAttribute(
    'aria-disabled',
    'true',
  )
})

test('what a scan could not read is fetched when it ends', async () => {
  const server = withLibrary()
  renderApp('/')
  await card('Shelf')
  const source = await stream()
  act(() => source.send('job', job({ id: 2 })))
  const ended = { id: 2, state: 'done_with_errors', failure_count: 1 } as const
  server.jobs = [job({ ...ended, failures: [{ item: 'bad.cbz', reason: 'it has no files' }] })]
  const sent = { ...job(ended), failures: undefined }

  act(() => source.send('job', sent))

  expect(await screen.findByText('bad.cbz')).toBeInTheDocument()
})

test('removing a library is confirmed, and says files are not deleted', async () => {
  const server = withLibrary()
  server.on('DELETE', '/api/libraries/1', () => {
    server.libraries = []
    return new Response(null, { status: 204 })
  })
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Remove' }))
  const dialog = screen.getByRole('dialog', { name: 'Remove “Shelf”?' })
  expect(dialog).toHaveTextContent('Your files are not deleted')
  await expectNoViolations()
  await user.click(within(dialog).getByRole('button', { name: 'Keep library' }))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(server.sent('DELETE', '/api/libraries/1')).toHaveLength(0)

  await user.click(screen.getByRole('button', { name: 'Remove' }))
  await user.click(screen.getByRole('button', { name: 'Remove library' }))

  await screen.findByText('You have no libraries yet.')
  expect(await heading('Libraries')).toHaveFocus()
})

test('a library can be renamed and its type changed, which scans it again', async () => {
  const server = withLibrary()
  server.on('PATCH', '/api/libraries/1', (request) => {
    server.libraries = [library(request.body as object)]
    return json(server.libraries[0])
  })
  server.on('POST', '/api/libraries/1/scan', () => json({ job_id: 4 }, 202))
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Edit' }))
  const dialog = screen.getByRole('dialog', { name: 'Edit “Shelf”' })
  await expectNoViolations()
  await user.clear(within(dialog).getByLabelText('Name'))
  await user.type(within(dialog).getByLabelText('Name'), 'Longbox')
  await user.click(within(dialog).getByRole('radio', { name: 'Manga' }))
  await user.click(within(dialog).getByRole('button', { name: 'Save' }))

  await card('Longbox')
  expect(server.sent('PATCH', '/api/libraries/1')[0]?.body).toEqual({
    name: 'Longbox',
    type: 'manga',
  })
  await waitFor(() => expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(1))
})

test('a session that ends while the app is open goes to login', async () => {
  const server = withLibrary()
  const { user, history } = renderApp('/')
  await card('Shelf')

  server.signedIn = false
  await user.click(screen.getByRole('button', { name: 'Scan now' }))

  await heading('Sign in')
  expect(history.location.pathname).toBe('/login')
  expect(FakeEventSource.open).toHaveLength(0)
})

test('focus stays on the card when an answer takes its button away', async () => {
  const server = withLibrary({ pending_missing: 41 })
  server.jobs = [job({ id: 7 })]
  server.on('POST', '/api/libraries/1/confirm-missing', () => json({ job_id: 8 }, 202))
  server.on('POST', '/api/jobs/7/cancel', () => new Response(null, { status: 204 }))
  const { user } = renderApp('/')
  const shelf = await card('Shelf')
  const title = within(shelf).getByRole('heading', { name: 'Shelf' })

  await user.click(await within(shelf).findByRole('button', { name: 'Cancel scan' }))
  await waitFor(() => expect(title).toHaveFocus())

  title.blur()
  await user.click(within(shelf).getByRole('button', { name: 'Mark as missing' }))
  await waitFor(() => expect(title).toHaveFocus())
})

test('scan now keeps the focus while it can’t be pressed', async () => {
  const server = withLibrary()
  server.on('POST', '/api/libraries/1/scan', () => {
    server.jobs = [job({ id: 4 })]
    return json({ job_id: 4 }, 202)
  })
  const { user } = renderApp('/')
  const scan = await screen.findByRole('button', { name: 'Scan now' })

  await user.click(scan)
  await screen.findByRole('button', { name: 'Cancel scan' })

  // A disabled button loses the focus in a browser, so it only says it is disabled.
  expect(scan).toHaveAttribute('aria-disabled', 'true')
  expect(scan).not.toBeDisabled()
  expect(scan).toHaveFocus()
  await user.click(scan)
  expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(1)
})

test.each([
  ['in the same dialog', false],
  ['after the dialog was closed', true],
])('a scan that failed to start is still owed %s', async (_, reopen) => {
  const server = withLibrary()
  server.on('PATCH', '/api/libraries/1', (request) => {
    server.libraries = [library(request.body as object)]
    return json(server.libraries[0])
  })
  let failures = 1
  server.on('POST', '/api/libraries/1/scan', () =>
    failures-- > 0 ? json({ detail: 'Something broke.' }, 500) : json({ job_id: 4 }, 202),
  )
  const { user } = renderApp('/')
  await user.click(await screen.findByRole('button', { name: 'Edit' }))
  await user.click(screen.getByRole('radio', { name: 'Manga' }))
  await user.click(screen.getByRole('button', { name: 'Save' }))
  await screen.findByRole('alert')
  await screen.findByText('Manga, read right to left')

  if (reopen) {
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    await user.click(screen.getByRole('button', { name: 'Edit' }))
  }
  await user.click(screen.getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(2)

  // And it is owed only once.
  await user.click(screen.getByRole('button', { name: 'Edit' }))
  await user.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(2)
})

test('an error about one scan goes when the next one comes', async () => {
  const server = withLibrary()
  server.jobs = [job({ id: 7 })]
  server.on('POST', '/api/jobs/7/cancel', () =>
    json({ detail: 'That job has already ended.', code: 'job_not_cancellable' }, 409),
  )
  server.on('POST', '/api/libraries/1/scan', () => json({ detail: 'Something broke.' }, 500))
  const { user } = renderApp('/')
  const source = await stream()

  await user.click(await screen.findByRole('button', { name: 'Cancel scan' }))
  await screen.findByText('That scan had already ended.')
  // It ended, and another has come and gone.
  server.jobs = [job({ id: 8, state: 'done' })]
  act(() => source.send('job', job({ id: 7, state: 'done' })))
  act(() => source.send('job', server.jobs[0]))
  await waitFor(() =>
    expect(screen.queryByText('That scan had already ended.')).not.toBeInTheDocument(),
  )

  await user.click(screen.getByRole('button', { name: 'Scan now' }))
  await screen.findByRole('alert')
  act(() => source.send('job', job({ id: 9, state: 'done' })))
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
})

test('the scan after marking comics missing is announced, however fast it ends', async () => {
  const server = withLibrary({ pending_missing: 41 })
  server.on('POST', '/api/libraries/1/confirm-missing', () => {
    server.jobs = [job({ id: 8, state: 'done' })]
    return json({ job_id: 8 }, 202)
  })
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Mark as missing' }))

  const status = within(await card('Shelf')).getByRole('status')
  await waitFor(() => expect(status).toHaveTextContent('Scan of Shelf finished.'))
})

test('an offline library doesn’t also list itself as unreadable', async () => {
  const server = withLibrary({ status: 'offline' })
  server.jobs = [
    job({
      state: 'done_with_errors',
      failure_count: 1,
      failures: [{ item: 'comics', reason: 'The library folder is not there.' }],
    }),
  ]
  renderApp('/')

  const shelf = await card('Shelf')

  await within(shelf).findByText(/last scan finished with problems/)
  expect(shelf).not.toHaveTextContent('could not be read')
})

test('a mark as missing that fails says so, with no scan to tie it to', async () => {
  const server = withLibrary({ pending_missing: 41 })
  server.on('POST', '/api/libraries/1/confirm-missing', () =>
    json({ detail: 'No comics are waiting to be confirmed as gone.' }, 409),
  )
  const { user } = renderApp('/')

  await user.click(await screen.findByRole('button', { name: 'Mark as missing' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('No comics are waiting')
})

test('cancel cancels the running scan, not the one queued behind it', async () => {
  const server = withLibrary()
  server.jobs = [job({ id: 1 })]
  server.on('POST', '/api/jobs/1/cancel', () => new Response(null, { status: 204 }))
  const { user } = renderApp('/')
  const source = await stream()
  await screen.findByRole('button', { name: 'Cancel scan' })

  act(() => source.send('job', job({ id: 2, state: 'queued' })))
  await user.click(screen.getByRole('button', { name: 'Cancel scan' }))

  expect(server.sent('POST', '/api/jobs/1/cancel')).toHaveLength(1)
  expect(server.sent('POST', '/api/jobs/2/cancel')).toHaveLength(0)
})

async function changeType(user: ReturnType<typeof renderApp>['user'], to: 'Manga' | 'Comics') {
  await user.click(screen.getByRole('radio', { name: to }))
  await user.click(screen.getByRole('button', { name: 'Save' }))
}

test('a change whose answer is lost still scans on the next save', async () => {
  const server = withLibrary()
  let lost = true
  server.on('PATCH', '/api/libraries/1', (request) => {
    server.libraries = [library(request.body as object)]
    if (lost) {
      lost = false
      throw new TypeError('the connection dropped')
    }
    return json(server.libraries[0])
  })
  server.on('POST', '/api/libraries/1/scan', () => json({ job_id: 4 }, 202))
  const { user } = renderApp('/')
  await user.click(await screen.findByRole('button', { name: 'Edit' }))
  await changeType(user, 'Manga')
  await screen.findByRole('alert')
  await screen.findByText('Manga, read right to left')
  expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(0)

  await user.click(screen.getByRole('button', { name: 'Save' }))

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(1)
})

test('a change that is refused owes no scan', async () => {
  const server = withLibrary()
  let refused = true
  server.on('PATCH', '/api/libraries/1', () => {
    if (refused) {
      refused = false
      return json({ detail: 'No.' }, 422)
    }
    return json(server.libraries[0])
  })
  const { user } = renderApp('/')
  await user.click(await screen.findByRole('button', { name: 'Edit' }))
  await changeType(user, 'Manga')
  await screen.findByRole('alert')

  await changeType(user, 'Comics')

  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(server.sent('POST', '/api/libraries/1/scan')).toHaveLength(0)
})

test('an edited name that is blank is pointed out, and takes the focus', async () => {
  const server = withLibrary()
  const { user } = renderApp('/')
  await user.click(await screen.findByRole('button', { name: 'Edit' }))
  const dialog = screen.getByRole('dialog')
  const name = within(dialog).getByLabelText('Name')
  expect(name).toBeRequired()
  expect(name).toHaveAttribute('name', 'name')
  expect(within(dialog).getByText('All fields are required.')).toBeInTheDocument()

  await user.clear(name)
  await user.click(within(dialog).getByRole('button', { name: 'Save' }))

  expect(name).toHaveAccessibleDescription('Enter a name for the library.')
  expect(name).toHaveFocus()
  expect(server.sent('PATCH', '/api/libraries/1')).toHaveLength(0)
})

test('the foot of the home page says which version is running', async () => {
  withLibrary()
  renderApp('/')

  const version = await screen.findByText(/^Tankobox 0\.1\.0/)
  const add = screen.getByRole('link', { name: 'Add a library' })
  expect(add.compareDocumentPosition(version)).toBe(Node.DOCUMENT_POSITION_FOLLOWING)
  await expectNoViolations()
})

test('the foot of the home page links to the source code, as the licence asks', async () => {
  withLibrary()
  renderApp('/')

  const source = await screen.findByRole('link', { name: 'Source code' })
  expect(source).toHaveAttribute('href', 'https://github.com/rgoshen/tankobox')
})

test('a version that cannot be asked for is left out, without an alert', async () => {
  const server = withLibrary()
  server.on('GET', '/api/about', () => json({ detail: 'No.' }, 500))
  const { queryClient } = renderApp('/')

  await card('Shelf')
  await waitFor(() => expect(queryClient.getQueryState(['about'])?.status).toBe('error'))
  expect(screen.queryByText(/^Tankobox ./)).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Source code' })).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})
