import { screen, waitFor, within } from '@testing-library/react'
import { expect, test } from 'vitest'

import { expectNoViolations } from './test/axe'
import { renderApp } from './test/render'
import { heading } from './test/screen'
import { json, library, Server } from './test/server'

async function onThisComputer() {
  const app = renderApp('/add')
  await app.user.click(await screen.findByRole('button', { name: /On this computer/ }))
  return app
}

async function chooseManga(user: ReturnType<typeof renderApp>['user']) {
  await user.click(await screen.findByRole('option', { name: 'manga' }))
  await user.click(await screen.findByRole('button', { name: 'Use “manga”' }))
}

test('after creating the account, asks where the library is', async () => {
  new Server()
  renderApp('/add')

  await heading('Where is your library?')
  expect(screen.getByRole('button', { name: /On this computer/ })).toBeInTheDocument()
  expect(screen.queryByText(/Cloud/)).not.toBeInTheDocument()
  await expectNoViolations()
})

test('with nothing mounted, shows the compose lines to add', async () => {
  const server = new Server()
  server.folders = { '': [] }

  await onThisComputer()

  const help = await screen.findByRole('region', { name: /can’t see any comics/ })
  // An empty shared folder looks the same as none, so that is said first.
  // Only the line to add: the example file has its `volumes:` already, and a second is refused.
  expect([...help.querySelectorAll('.command code')].map((c) => c.textContent)).toEqual([
    '- /path/to/your/comics:/libraries/comics:ro',
    'docker compose up -d',
  ])
  for (const name of ['Copy volume line', 'Copy start command']) {
    expect(within(help).getByRole('button', { name })).toBeInTheDocument()
  }
  expect(help.textContent).toMatch(/under volumes:/)
  expect(help.textContent).toMatch(/put your comics in that folder.*If not.*\/libraries\/comics.*docker compose up -d/s)
  await expectNoViolations()
})

test('folder picker works with only the keyboard', async () => {
  const server = new Server()
  server.folders = { '': ['comics', 'manga'], manga: ['漫画', 'done'], 'manga/漫画': [] }
  server.on('POST', '/api/libraries', () => json(library({ path: 'manga/漫画' }), 201))
  const { user } = renderApp('/add')

  ;(await screen.findByRole('button', { name: /On this computer/ })).focus()
  await user.keyboard('{Enter}')

  const list = await screen.findByRole('listbox', { name: 'Folders' })
  await within(list).findByRole('option', { name: 'comics' })
  expect(list).toHaveFocus()
  await expectNoViolations()

  await user.keyboard('{ArrowDown}{Enter}')
  await within(list).findByRole('option', { name: '漫画' })
  expect(list).toHaveFocus()

  // Left goes up, with the folder just left highlighted.
  await user.keyboard('{ArrowLeft}')
  await waitFor(() =>
    expect(within(list).getByRole('option', { name: 'manga' })).toHaveAttribute(
      'aria-selected',
      'true',
    ),
  )
  expect(list).toHaveAttribute(
    'aria-activedescendant',
    within(list).getByRole('option', { name: 'manga' }).id,
  )
  await user.keyboard('{ArrowRight}')
  await within(list).findByRole('option', { name: '漫画' })
  await user.keyboard('{Enter}')
  await within(list).findByRole('option', { name: 'No folders inside this one' })
  await expectNoViolations()

  await user.tab()
  expect(screen.getByRole('button', { name: 'Use “漫画”' })).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(screen.getByRole('radio', { name: 'Comics' })).toHaveFocus()
  expect(screen.getByLabelText('Name')).toHaveValue('漫画')
  await expectNoViolations()
  await user.tab()
  await user.tab()
  await user.keyboard('{Enter}')

  await waitFor(() =>
    expect(server.sent('POST', '/api/libraries')[0]?.body).toEqual({
      name: '漫画',
      type: 'comics',
      path: 'manga/漫画',
    }),
  )
  await heading('Libraries')
})

test('the arrows, Home and End move through the folders', async () => {
  const server = new Server()
  server.folders = { '': ['a', 'b', 'c'] }
  const { user } = await onThisComputer()
  await screen.findByRole('option', { name: 'a' })
  const selected = () => screen.getByRole('option', { selected: true }).textContent

  await user.keyboard('{End}')
  expect(selected()).toBe('c')
  await user.keyboard('{ArrowDown}{ArrowUp}')
  expect(selected()).toBe('b')
  await user.keyboard('{Home}{ArrowUp}')
  expect(selected()).toBe('a')
  await user.keyboard('{PageDown}')
  expect(selected()).toBe('c')
})

test('the path shows where the picker is, and goes back there', async () => {
  const server = new Server()
  server.folders = { '': ['manga'], manga: ['done'], 'manga/done': [] }
  const { user } = await onThisComputer()
  await user.click(await screen.findByRole('option', { name: 'manga' }))
  await user.click(await screen.findByRole('option', { name: 'done' }))

  const path = screen.getByRole('navigation', { name: 'Folder path' })
  expect(within(path).getByRole('button', { name: 'done' })).toHaveAttribute(
    'aria-current',
    'location',
  )
  await user.click(within(path).getByRole('button', { name: 'Libraries folder' }))

  await screen.findByRole('option', { name: 'manga' })
  expect(screen.getByRole('listbox')).toHaveFocus()
  expect(screen.getByRole('button', { name: 'Use the whole libraries folder' })).toBeEnabled()
})

test.each([[[]], [['more']]])(
  'with comics in the libraries folder itself, it can be chosen (folders beside: %j)',
  async (beside) => {
    const server = new Server()
    server.folders = { '': beside }
    server.topFiles = true
    server.on('POST', '/api/libraries', () => json(library({ path: '' }), 201))
    const { user } = await onThisComputer()

    const list = await screen.findByRole('listbox', { name: 'Folders' })
    expect(list).toHaveFocus()
    const whole = screen.getByRole('button', { name: 'Use the whole libraries folder' })
    await waitFor(() => expect(whole).toBeEnabled())
    await user.tab()
    expect(whole).toHaveFocus()
    await expectNoViolations()
    await user.keyboard('{Enter}')

    expect(screen.getByRole('radio', { name: 'Comics' })).toHaveFocus()
    expect(screen.getByLabelText('Name')).toHaveValue('Library')
    expect(screen.getByText(/^Folder:/)).toHaveTextContent('Folder: Libraries folder')
    await expectNoViolations()

    await user.click(screen.getByRole('button', { name: 'Choose another folder' }))
    await user.click(
      await screen.findByRole('button', { name: 'Use the whole libraries folder' }),
    )
    await user.click(screen.getByRole('button', { name: 'Add library' }))

    await waitFor(() =>
      expect(server.sent('POST', '/api/libraries')[0]?.body).toEqual({
        name: 'Library',
        type: 'comics',
        path: '',
      }),
    )
  },
)

const COMICS_HERE = 'No folders here, but comics can be: use the whole libraries folder.'
const KEPT_APART = 'Keeping comics and manga, or several drives, apart? Choose a folder instead.'

test('with only comics at the top, says the whole folder can be used', async () => {
  const server = new Server()
  server.folders = { '': [] }
  server.topFiles = true

  await onThisComputer()

  expect(await screen.findByRole('option', { name: COMICS_HERE })).toBeInTheDocument()
  expect(screen.getByRole('status')).toHaveTextContent(COMICS_HERE)
  expect(screen.queryByText(KEPT_APART)).not.toBeInTheDocument()
})

test('with folders at the top, says when to choose one of them instead', async () => {
  const server = new Server()
  server.folders = { '': ['comics', 'manga'], comics: [] }
  const { user } = await onThisComputer()

  await screen.findByRole('option', { name: 'comics' })
  const whole = screen.getByRole('button', { name: 'Use the whole libraries folder' })
  expect(whole).toHaveAccessibleDescription(KEPT_APART)
  await expectNoViolations()

  // Only at the top, where the whole folder is what is on offer.
  await user.click(screen.getByRole('option', { name: 'comics' }))
  expect(await screen.findByRole('option', { name: 'No folders inside this one' })).toBeVisible()
  expect(screen.queryByText(KEPT_APART)).not.toBeInTheDocument()
})

test('choosing manga explains that it reads right to left', async () => {
  new Server()
  const { user } = await onThisComputer()
  await chooseManga(user)

  const manga = screen.getByRole('radio', { name: 'Manga' })
  await user.click(manga)

  expect(manga).toBeChecked()
  expect(manga).toHaveAccessibleDescription(/right to left/)
})

test('a folder that overlaps a library shows the reason', async () => {
  const server = new Server()
  const reason = 'That folder overlaps the library “Shelf”. Libraries can’t share folders.'
  server.on('POST', '/api/libraries', () => json({ detail: reason }, 409))
  const { user } = await onThisComputer()
  await chooseManga(user)

  await user.click(screen.getByRole('button', { name: 'Add library' }))

  expect(await screen.findByRole('alert')).toHaveTextContent(reason)
})

test('a library needs a name', async () => {
  const server = new Server()
  const { user } = await onThisComputer()
  await chooseManga(user)
  await user.clear(screen.getByLabelText('Name'))

  await user.click(screen.getByRole('button', { name: 'Add library' }))

  expect(screen.getByLabelText('Name')).toHaveAccessibleDescription(/Enter a name/)
  expect(server.sent('POST', '/api/libraries')).toHaveLength(0)
})

test('a folder that can’t be listed says why, and offers the top again', async () => {
  const server = new Server()
  server.folders = { '': ['gone'] }
  const { user } = await onThisComputer()
  await user.click(await screen.findByRole('option', { name: 'gone' }))

  expect(await screen.findByRole('alert')).toHaveTextContent("That folder doesn't exist.")
  await expectNoViolations()
  await user.click(screen.getByRole('button', { name: 'Back to the top folder' }))

  expect(await screen.findByRole('option', { name: 'gone' })).toBeInTheDocument()
  expect(screen.getByRole('listbox')).toHaveFocus()
})

test('a long list of folders can be filtered', async () => {
  const server = new Server()
  server.folders = { '': Array.from({ length: 2000 }, (_, n) => `series ${n}`) }
  const { user } = await onThisComputer()

  await user.type(await screen.findByLabelText('Filter folders'), 'SERIES 1999')

  expect(screen.getAllByRole('option')).toHaveLength(1)
})

test('with nothing mounted, focus goes to what to do, and to the list once there is one', async () => {
  const server = new Server()
  server.folders = { '': [] }
  const { user } = await onThisComputer()

  const help = await screen.findByRole('region', { name: /can’t see any comics/ })
  expect(help).toHaveFocus()

  await user.click(screen.getByRole('button', { name: 'Look again' }))
  expect(screen.getByRole('button', { name: 'Look again' })).toHaveFocus()

  server.folders = { '': ['comics'] }
  await user.click(screen.getByRole('button', { name: 'Look again' }))

  await screen.findByRole('option', { name: 'comics' })
  expect(screen.getByRole('listbox')).toHaveFocus()
})

test('a folder with nothing inside says so to a screen reader', async () => {
  new Server()
  const { user } = await onThisComputer()
  await screen.findByRole('option', { name: 'comics' })
  const status = screen.getByRole('status')
  expect(status).toBeEmptyDOMElement()

  await user.click(screen.getByRole('option', { name: 'comics' }))

  await waitFor(() => expect(status).toHaveTextContent('No folders inside this one'))
})

test('choosing another folder starts from where the person was', async () => {
  const server = new Server()
  server.folders = { '': ['manga'], manga: ['done'], 'manga/done': [] }
  const { user } = await onThisComputer()
  await user.click(await screen.findByRole('option', { name: 'manga' }))
  await user.click(await screen.findByRole('option', { name: 'done' }))
  await user.click(await screen.findByRole('button', { name: 'Use “done”' }))

  await user.click(screen.getByRole('button', { name: 'Choose another folder' }))

  expect(await screen.findByRole('button', { name: 'Use “done”' })).toBeInTheDocument()
  expect(screen.getByRole('listbox')).toHaveFocus()
})

test('the name of a new library is a named, required field', async () => {
  new Server()
  const { user } = await onThisComputer()
  await chooseManga(user)

  const name = screen.getByLabelText('Name')
  expect(name).toBeRequired()
  expect(name).toHaveAttribute('name', 'name')
  expect(screen.getByText('All fields are required.')).toBeInTheDocument()
})

test('a folder that can’t be listed leaves focus on the way out, and then in the list', async () => {
  const server = new Server()
  server.folders = { '': ['gone'] }
  const { user } = await onThisComputer()
  await screen.findByRole('option', { name: 'gone' })

  await user.keyboard('{Enter}')

  const back = await screen.findByRole('button', { name: 'Back to the top folder' })
  await waitFor(() => expect(back).toHaveFocus())
  await user.keyboard('{Enter}')
  await waitFor(() => expect(screen.getByRole('listbox')).toHaveFocus())
})

test('a top folder that can’t be listed leaves focus on trying again, each time', async () => {
  const server = new Server()
  let failures = 2
  server.on('GET', '/api/folders', () =>
    failures-- > 0
      ? json({ detail: 'Broken.' }, 500)
      : json({ path: '', folders: [{ name: 'comics', path: 'comics' }], mounted: true }),
  )
  const { user } = await onThisComputer()

  for (const tries of [1, 2]) {
    const again = await screen.findByRole('button', { name: 'Try again' })
    await waitFor(() => expect(again, `try ${tries}`).toHaveFocus())
    await user.keyboard('{Enter}')
  }

  await screen.findByRole('option', { name: 'comics' })
  expect(screen.getByRole('listbox')).toHaveFocus()
})
