/** Keyboard only, as the design asks: the whole move is done without a mouse. */
import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type Page, setUp, test, where } from '../../web/e2e/fixtures.ts'

const HEADERS = { 'X-Tankobox': '1' }

/** Adds a library at a folder of the mount and waits for its first scan, as addLibrary does. */
async function addLibraryAt(page: Page, url: string, at: string): Promise<number> {
  const added = await page.request.post(`${url}/api/libraries`, {
    data: { name: 'Invented', type: 'comics', path: at },
    headers: HEADERS,
  })
  expect(added.ok(), `${added.url()} answered ${added.status()}`).toBe(true)
  const { id } = (await added.json()) as { id: number }
  await expect
    .poll(
      async () => {
        const jobs = (await (
          await page.request.get(`${url}/api/jobs/latest-scans`)
        ).json()) as { library_id: number; state: string; failure_count: number }[]
        const job = jobs.find((j) => j.library_id === id)
        return job && `${job.state}, ${job.failure_count} failures`
      },
      { timeout: 60_000, intervals: [500] },
    )
    .toBe('done, 0 failures')
  return id
}

test('a library whose folder moved is switched to its new folder, keeping progress', async ({
  page,
  server,
}) => {
  await server.start('move', { mountAt: '/libraries' })
  await setUp(page, server)
  // The comics live in a folder of their own, so the folder can be renamed under them.
  mkdirSync(path.join(server.library, 'a'))
  renameSync(path.join(server.library, 'Series A'), path.join(server.library, 'a/Series A'))
  // A wrong folder beside it: a comic of the same name, but not this library's copy.
  const mine = readFileSync(path.join(server.library, 'a/Series A/Invented 001.cbz'))
  mkdirSync(path.join(server.library, 'wrong/Series A'), { recursive: true })
  writeFileSync(
    path.join(server.library, 'wrong/Series A/Invented 001.cbz'),
    Buffer.concat([mine, Buffer.from('!')]),
  )

  const library = await addLibraryAt(page, server.url, 'a')

  // Read to page 2, and wait for the place to be saved.
  await page.goto(`${server.url}/libraries/${library}`)
  const cell = page.getByRole('grid', { name: 'Comics' }).getByRole('link').first()
  await cell.focus()
  await page.keyboard.press('Enter')
  const address = page.url()
  const comicId = Number(/\/comics\/(\d+)/.exec(address)?.[1])
  await page.getByRole('link', { name: 'Read', exact: true }).focus()
  await page.keyboard.press('Enter')
  await expect(where(page)).toHaveText('Page 1 of 5')
  await page.keyboard.press('ArrowRight')
  await expect(where(page)).toHaveText('Page 2 of 5')
  // The place saved is the page's index: the reader's "Page 2" is page 1.
  await expect
    .poll(async () => {
      const detail = (await (
        await page.request.get(`${server.url}/api/comics/${comicId}`)
      ).json()) as { progress: { page: number } | null }
      return detail.progress?.page ?? null
    })
    .toBe(1)

  // The folder is renamed under the library, and a scan finds it gone.
  renameSync(path.join(server.library, 'a'), path.join(server.library, 'b'))
  await page.goto(server.url)
  const card = page.getByRole('article', { name: 'Invented' })
  await card.getByRole('button', { name: 'Scan now' }).focus()
  await page.keyboard.press('Enter')
  await expect(card).toContainText('This library is offline')
  await expect(card).not.toContainText('no longer in')

  // The card offers to move the library to its folder.
  await card.getByRole('button', { name: 'Has its folder moved?' }).focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Change folder of “Invented”' })
  await expect(dialog).toBeVisible()

  // A wrong folder with a comic of the same name is refused. The dialog may open with the
  // focus on the crumbs, and the lists load, so each key is waited for before the next.
  const list = dialog.getByRole('listbox')
  await expect(list.getByRole('option', { name: 'wrong' })).toBeVisible()
  await list.focus()
  await page.keyboard.press('ArrowDown')
  await expect(list.getByRole('option', { name: 'wrong' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  await page.keyboard.press('Enter')
  const useWrong = dialog.getByRole('button', { name: 'Use “wrong”' })
  await expect(useWrong).toBeEnabled()
  await useWrong.focus()
  await page.keyboard.press('Enter')
  await expect(dialog.getByRole('heading', { level: 3 })).toHaveText(
    'None of this library’s comics were found here. Choose another folder.',
  )
  await expect(dialog.getByRole('button', { name: 'Use this folder' })).toHaveCount(0)

  // The right folder is chosen from where the person was.
  await dialog.getByRole('button', { name: 'Choose another folder' }).focus()
  await page.keyboard.press('Enter')
  await expect(list).toBeFocused()
  await page.keyboard.press('ArrowLeft')
  await expect(list.getByRole('option', { name: 'b' })).toBeVisible()
  await page.keyboard.press('ArrowUp')
  await expect(list.getByRole('option', { name: 'b' })).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Enter')
  const useB = dialog.getByRole('button', { name: 'Use “b”' })
  await expect(useB).toBeEnabled()
  await useB.focus()
  await page.keyboard.press('Enter')
  const found = dialog.getByRole('heading', { level: 3 })
  await expect(found).toHaveText('2 of 2 comics found here.')
  await expect(found).toBeFocused()
  await expect(dialog.getByRole('button', { name: 'Use this folder' })).toBeVisible()

  await dialog.getByRole('button', { name: 'Use this folder' }).focus()
  await page.keyboard.press('Enter')
  await expect(dialog).toHaveCount(0)
  await expect(card).toContainText('in b')
  await expect(card.getByRole('status').filter({ hasText: 'finished' })).toHaveText(
    'Scan of Invented finished.',
  )

  // The comic kept its place.
  await page.goto(address)
  await expect(page.getByTestId('progress')).toHaveText('Page 2 of 5')
})

test('a library whose folder and every file were renamed is matched by their pages', async ({
  page,
  server,
}) => {
  await server.start('move', { mountAt: '/libraries' })
  await setUp(page, server)
  // The comics live in a folder of their own, so the folder can be renamed under them.
  mkdirSync(path.join(server.library, 'a'))
  renameSync(path.join(server.library, 'Series A'), path.join(server.library, 'a/Series A'))

  const library = await addLibraryAt(page, server.url, 'a')

  // Read to page 2, and wait for the place to be saved.
  await page.goto(`${server.url}/libraries/${library}`)
  const cell = page.getByRole('grid', { name: 'Comics' }).getByRole('link').first()
  await cell.focus()
  await page.keyboard.press('Enter')
  const address = page.url()
  await page.getByRole('link', { name: 'Read', exact: true }).focus()
  await page.keyboard.press('Enter')
  await expect(where(page)).toHaveText('Page 1 of 5')
  await page.keyboard.press('ArrowRight')
  await expect(where(page)).toHaveText('Page 2 of 5')
  await expect
    .poll(async () => {
      const detail = (await (
        await page.request.get(
          `${server.url}/api/comics/${Number(/\/comics\/(\d+)/.exec(address)?.[1])}`,
        )
      ).json()) as { progress: { page: number } | null }
      return detail.progress?.page ?? null
    })
    .toBe(1)

  // The folder is renamed, and each file in it too: the quick check can find none.
  renameSync(path.join(server.library, 'a'), path.join(server.library, 'b'))
  renameSync(
    path.join(server.library, 'b/Series A/Invented 001.cbz'),
    path.join(server.library, 'b/Series A/First Tale.cbz'),
  )
  renameSync(
    path.join(server.library, 'b/Series A/Invented 002.cbz'),
    path.join(server.library, 'b/Series A/Second Tale.cbz'),
  )

  await page.goto(server.url)
  const card = page.getByRole('article', { name: 'Invented' })
  await card.getByRole('button', { name: 'Edit' }).focus()
  await page.keyboard.press('Enter')
  const edit = page.getByRole('dialog', { name: 'Edit “Invented”' })
  await edit.getByRole('button', { name: 'Change folder…' }).focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Change folder of “Invented”' })
  await expect(dialog).toBeVisible()

  // The one folder is chosen: the quick check finds none of the comics.
  const list = dialog.getByRole('listbox')
  await expect(list.getByRole('option', { name: 'b' })).toBeVisible()
  await list.focus()
  // The option is the first and already selected; Enter opens it, and then the
  // button offers that folder.
  await page.keyboard.press('Enter')
  const useB = dialog.getByRole('button', { name: 'Use “b”' })
  await expect(useB).toBeEnabled()
  await useB.focus()
  await page.keyboard.press('Enter')
  await expect(dialog.getByRole('heading', { level: 3 })).toHaveText(
    'None of this library’s comics were found here. Choose another folder.',
  )
  await expect(dialog.getByRole('button', { name: 'Use this folder' })).toHaveCount(0)

  // Looking inside the files finds them by their pages.
  const look = dialog.getByRole('button', { name: 'Look inside the files' })
  await expect(look).toBeVisible()
  await look.focus()
  await page.keyboard.press('Enter')
  await expect(dialog.getByRole('status')).toHaveText('Looking inside the files…')
  const found = dialog.getByRole('heading', { level: 3 })
  await expect(found).toHaveText('2 of 2 comics found here.', { timeout: 60_000 })
  await expect(found).toBeFocused()
  await expect(dialog.getByRole('button', { name: 'Use this folder' })).toBeVisible()

  await dialog.getByRole('button', { name: 'Use this folder' }).focus()
  await page.keyboard.press('Enter')
  await expect(dialog).toHaveCount(0)
  await expect(card).toContainText('in b')
  await expect(card.getByRole('status').filter({ hasText: 'finished' })).toHaveText(
    'Scan of Invented finished.',
  )

  // The comic kept its place.
  await page.goto(address)
  await expect(page.getByTestId('progress')).toHaveText('Page 2 of 5')
})
