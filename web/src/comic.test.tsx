import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'

import { expectNoViolations } from './test/axe'
import { renderApp } from './test/render'
import { heading } from './test/screen'
import { statusOf } from './reader/resume'
import { comic, type ComicDetail, detail, field, json, library, Server } from './test/server'

function withComic(changes: Partial<ComicDetail> = {}, type: 'comics' | 'manga' = 'comics') {
  const server = new Server()
  server.libraries = [library({ type })]
  let comic = detail(changes)
  server.on('GET', '/api/comics/1', () => json(comic))
  server.on('PUT', '/api/comics/1/progress', (request) => {
    const { page, finished } = request.body as { page: number; finished: boolean }
    const status = statusOf(page, finished)
    const last_read_at = '2026-05-01T00:00:00Z'
    comic = { ...comic, progress: { page, finished, status, status_changed_at: null, last_read_at } }
    return json(comic.progress)
  })
  server.on('DELETE', '/api/comics/1', () => new Response(null, { status: 204 }))
  return server
}

const fields = {
  Series: field('Saga'),
  Volume: field('2'),
  Number: field('5'),
  Writer: field('A. Writer'),
  CoverArtist: field('B. Artist'),
  Summary: field('First line.\nSecond line.'),
  Year: field('2012'),
  Month: field('3'),
  Manga: field('No'),
  PageCount: field('99'),
}

/** The text of one fact on the page. */
function fact(name: string): string | null | undefined {
  return screen.queryByText(name, { selector: 'dt' })?.nextElementSibling?.textContent
}

test('shows the cover, the stored details under plain names, and the file', async () => {
  withComic({ fields })
  renderApp('/comics/1')

  await heading('Saga #5')

  expect(fact('Series')).toBe('Saga')
  expect(fact('Volume')).toBe('2')
  expect(fact('Issue')).toBe('5')
  expect(fact('Writer')).toBe('A. Writer')
  expect(fact('Cover artist')).toBe('B. Artist')
  expect(fact('Summary')).toBe('First line.\nSecond line.')
  expect(fact('Published')).toBe('2012-03')
  expect(fact('Path')).toBe('Saga/Saga 005.cbz')
  expect(fact('Size')).toBe('50 MB')
  expect(fact('Pages')).toBe('20')
  expect(fact('Format')).toBe('CBZ')
  expect(fact('Added')).toContain('2026')
  expect(fact('Page count')).toBeUndefined()
  // The cover is asked for by its fingerprint.
  await waitFor(() =>
    expect(document.querySelector('img')).toHaveAttribute('src', '/api/comics/1/cover?v=f1'),
  )
  await expectNoViolations()
})

test('manga has a volume and a chapter, read from right to left', async () => {
  withComic({ fields: { ...fields, Title: field('漫画') }, reading_direction: 'rtl' }, 'manga')
  renderApp('/comics/1')

  await heading('漫画')

  expect(fact('Chapter')).toBe('5')
  expect(fact('Issue')).toBeUndefined()
  expect(fact('Reading direction')).toBe('Right to left')
})

test('a comic with nothing known about it is named by its file', async () => {
  withComic({ fingerprint: null, page_count: null, format: 'folder', modified_at: null })
  renderApp('/comics/1')

  await heading('Saga 005.cbz')

  expect(fact('Format')).toBe('Folder of images')
  expect(fact('Pages')).toBe('Not known')
  expect(document.querySelector('img')).not.toBeInTheDocument()
})

test('marks as read and as unread', async () => {
  const server = withComic()
  const { user } = renderApp('/comics/1')
  const progress = await screen.findByTestId('progress')
  expect(progress).toHaveTextContent('Not read yet')
  const read = screen.getByRole('button', { name: 'Mark as read' })
  const unread = screen.getByRole('button', { name: 'Mark as unread' })
  expect(unread).toHaveAttribute('aria-disabled', 'true')
  await user.click(unread)
  expect(server.sent('PUT', '/api/comics/1/progress')).toHaveLength(0)

  await user.click(read)

  await waitFor(() => expect(progress).toHaveTextContent('Read'))
  expect(server.sent('PUT', '/api/comics/1/progress')[0]?.body).toEqual({
    page: 19,
    finished: true,
  })
  // The button stays, so the focus is not lost.
  expect(read).toHaveFocus()
  await user.click(unread)
  await waitFor(() => expect(progress).toHaveTextContent('Not read yet'))
  expect(server.sent('PUT', '/api/comics/1/progress')[1]?.body).toEqual({
    page: 0,
    finished: false,
  })
})

test('says where reading got to, and there is no Read button yet', async () => {
  const last_read_at = '2026-01-01T00:00:00Z'
  const status = 'in_progress'
  withComic({ progress: { page: 4, finished: false, status, status_changed_at: null, last_read_at } })
  renderApp('/comics/1')

  expect(await screen.findByTestId('progress')).toHaveTextContent('Page 5 of 20')
  expect(screen.queryByRole('button', { name: /^Read/ })).not.toBeInTheDocument()
})

test('a missing comic can be removed after being told no file is deleted', async () => {
  const server = withComic({ file_status: 'missing', status_reason: null })
  const { user, history } = renderApp('/comics/1')
  await screen.findByText('Missing: its file is no longer in the folder.')

  await user.click(screen.getByRole('button', { name: 'Remove from Tankobox' }))
  const dialog = screen.getByRole('dialog')
  expect(dialog).toHaveTextContent('No file is deleted')
  await expectNoViolations()
  await user.click(within(dialog).getByRole('button', { name: 'Keep comic' }))
  expect(server.sent('DELETE', '/api/comics/1')).toHaveLength(0)
  await user.click(screen.getByRole('button', { name: 'Remove from Tankobox' }))
  await user.click(
    within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove comic' }),
  )

  await waitFor(() => expect(history.location.pathname).toBe('/libraries/1'))
  expect(server.sent('DELETE', '/api/comics/1')).toHaveLength(1)
})

test('links back to its library', async () => {
  withComic()
  const { user, history } = renderApp('/comics/1')

  await user.click(await screen.findByRole('link', { name: 'Back to Shelf' }))

  await heading('Shelf')
  expect(history.location.pathname).toBe('/libraries/1')
})

test('only a missing comic can be removed', async () => {
  withComic()
  renderApp('/comics/1')

  await screen.findByTestId('progress')

  expect(screen.queryByRole('button', { name: 'Remove from Tankobox' })).not.toBeInTheDocument()
})

test('an unreadable comic says why', async () => {
  withComic({ file_status: 'unreadable', status_reason: 'It is cut off.' })
  renderApp('/comics/1')

  expect(await screen.findByText('Unreadable: It is cut off.')).toBeInTheDocument()
})

test('a comic that is not there is a page not found', async () => {
  const server = withComic()
  server.on('GET', '/api/comics/1', () =>
    json({ detail: 'There is no such comic.', code: 'comic_not_found' }, 404),
  )
  renderApp('/comics/1')

  await heading('Page not found')
})

test('an address that names no comic asks for nothing', async () => {
  const server = withComic()
  renderApp('/comics/one')

  await heading('Page not found')
  expect(server.requests.filter((r) => r.url.startsWith('/api/comics'))).toEqual([])
  await expectNoViolations()
})

test('a failed change is said', async () => {
  const server = withComic()
  server.on('PUT', '/api/comics/1/progress', () => json({ detail: 'Broke.' }, 500))
  const { user } = renderApp('/comics/1')

  await user.click(await screen.findByRole('button', { name: 'Mark as read' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong')
})

test.each([
  [1, '1 byte'],
  [745, '745 bytes'],
  [2048, '2 kB'],
])('a file of %d bytes is shown as %s', async (size, shown) => {
  withComic(detail({ size }))
  renderApp('/comics/1')

  expect(await screen.findByText(shown)).toBeInTheDocument()
})

test('a missing comic with no stored cover shows its title at once', async () => {
  withComic({ file_status: 'missing' })
  renderApp('/comics/1')
  await heading('Saga 005.cbz')
  await waitFor(() => expect(document.querySelector('img')).toHaveAttribute('src'))

  fireEvent.error(document.querySelector('img')!)

  expect(document.querySelector('img')).not.toBeInTheDocument()
})

test('the links on the page are big enough to touch', async () => {
  withComic()
  renderApp('/comics/1')

  expect(await screen.findByRole('link', { name: /^Back to/ })).toHaveClass('tap')
  expect(screen.getByRole('link', { name: 'Tankobox' })).toHaveClass('wordmark')
  const styles = readFileSync(join(import.meta.dirname, 'styles.css'), 'utf8')
  for (const selector of ['.tap', 'a.wordmark']) {
    const rule = styles.match(new RegExp(`\\n${selector.replace('.', '\\.')}\\s*{([^}]*)}`))?.[1]
    expect(rule, selector).toMatch(/display:\s*inline-flex;/)
    expect(rule, selector).toMatch(/min-height:\s*2\.75rem;/)
  }
})

test('the way out of a page that is not there, and a folder, are big enough to touch', async () => {
  withComic()
  renderApp('/comics/nothing')

  expect(await screen.findByRole('link', { name: 'Go to your libraries' })).toHaveClass('tap')
  const styles = readFileSync(join(import.meta.dirname, 'styles.css'), 'utf8')
  expect(styles.match(/\n\.folders li\s*{([^}]*)}/)?.[1]).toMatch(/min-height:\s*2\.75rem;/)
})

test('the Read button says where it will start', async () => {
  for (const [progress, name] of [
    [null, 'Read'],
    [{ page: 0, finished: false }, 'Read'],
    [{ page: 11, finished: false }, 'Continue on page 12'],
    [{ page: 3, finished: true }, 'Continue on page 4'],
    [{ page: 0, finished: true }, 'Read again'],
    [{ page: 19, finished: true }, 'Read again'],
    [{ page: 19, finished: false }, 'Continue on page 20'],
  ] as const) {
    const kept = progress && {
      ...progress,
      status: statusOf(progress.page, progress.finished),
      status_changed_at: null,
      last_read_at: '2026-05-01T00:00:00Z',
    }
    withComic({ progress: kept })
    const view = renderApp('/comics/1')
    expect(await screen.findByRole('link', { name })).toHaveAttribute('href', '/comics/1/read')
    view.unmount()
  }
})

test('there is no Read button where there is nothing to read', async () => {
  for (const changes of [
    { file_status: 'missing' as const },
    { file_status: 'unreadable' as const },
    { fingerprint: null },
    { page_count: null },
    { page_count: 0 },
  ]) {
    withComic(changes)
    const view = renderApp('/comics/1')
    await screen.findByRole('button', { name: 'Mark as read' })
    expect(screen.queryByRole('link', { name: /^(Read|Continue)/ })).not.toBeInTheDocument()
    view.unmount()
  }
})

/** A request the test answers when it likes. */
function deferred() {
  let resolve: (response: Response) => void
  const response = new Promise<Response>((done) => {
    resolve = done
  })
  return { response, answer: (body: Response) => resolve(body) }
}

const stored = {
  page: 19,
  finished: true,
  status: 'read' as const,
  status_changed_at: null,
  last_read_at: '2026-05-01T00:00:00Z',
}

test('a mark stored after the page was opened again keeps what has been read since', async () => {
  const server = withComic({ fields: { Title: field('Old') } })
  const put = deferred()
  server.on('PUT', '/api/comics/1/progress', () => put.response)
  const { user, history } = renderApp('/comics/1')
  await user.click(await screen.findByRole('button', { name: 'Mark as read' }))
  await user.click(screen.getByRole('link', { name: 'Back to Shelf' }))
  await heading('Shelf')
  server.on('GET', '/api/comics/1', () => json(detail({ fields: { Title: field('New') } })))
  history.push('/comics/1')
  await heading('New')
  // What is read again after the mark is not back yet.
  server.on('GET', '/api/comics/1', () => new Promise<Response>(() => {}))

  put.answer(json(stored))

  await waitFor(() => expect(screen.getByTestId('progress')).toHaveTextContent('Read'))
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('New')
})

test.each([
  ['the page is open', false],
  ['the page has been left', true],
])('a read begun before a mark does not undo it, where %s', async (_, leave) => {
  const server = withComic()
  const put = deferred()
  server.on('PUT', '/api/comics/1/progress', () => put.response)
  const { user, queryClient } = renderApp('/comics/1')
  await user.click(await screen.findByRole('button', { name: 'Mark as read' }))
  const older = deferred()
  server.on('GET', '/api/comics/1', () => older.response)
  void queryClient.invalidateQueries({ queryKey: ['comic', 1] })
  await waitFor(() => expect(server.sent('GET', '/api/comics/1')).toHaveLength(2))
  if (leave) {
    await user.click(screen.getByRole('link', { name: 'Back to Shelf' }))
    await heading('Shelf')
  }
  server.on('GET', '/api/comics/1', () => json(detail({ progress: stored })))

  put.answer(json(stored))
  await new Promise((resolve) => setTimeout(resolve, 20))
  older.answer(json(detail()))
  await new Promise((resolve) => setTimeout(resolve, 20))

  expect(queryClient.getQueryData(['comic', 1])).toMatchObject({ progress: stored })
})

test('libraries that can’t be read are said, and no type is guessed', async () => {
  const server = withComic({ fields }, 'manga')
  server.on('GET', '/api/libraries', () => json({ detail: 'Broken.' }, 500))
  const { user } = renderApp('/comics/1')

  expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong')
  expect(fact('Issue')).toBeUndefined()
  await expectNoViolations()
  const again = () => screen.getByRole('button', { name: 'Try again' })
  await waitFor(() => expect(again()).toHaveFocus())
  // It fails once more, and the way to try again still has the focus.
  await user.keyboard('{Enter}')
  await waitFor(() => expect(server.sent('GET', '/api/libraries')).toHaveLength(2))
  await waitFor(() => expect(again()).toHaveFocus())
  server.on('GET', '/api/libraries', () => json([library({ type: 'manga' })]))
  await user.keyboard('{Enter}')

  await waitFor(() => expect(fact('Chapter')).toBe('5'))
})

test('forward after removing a comic finds no comic there', async () => {
  const server = withComic({ file_status: 'missing' })
  server.comics = [comic({ id: 1, file_status: 'missing' })]
  server.on('DELETE', '/api/comics/1', () => {
    server.comics = []
    server.on('GET', '/api/comics/1', () =>
      json({ detail: 'There is no such comic.', code: 'comic_not_found' }, 404),
    )
    return new Response(null, { status: 204 })
  })
  const { user, history } = renderApp('/libraries/1')
  await heading('Shelf')
  history.push('/comics/1', { fromLibrary: true })
  await user.click(await screen.findByRole('button', { name: 'Remove from Tankobox' }))
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove comic' }))
  await waitFor(() => expect(history.location.pathname).toBe('/libraries/1'))

  history.forward()

  await heading('Page not found')
})
