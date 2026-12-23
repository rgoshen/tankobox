/** What every browser test starts from. */
import { type APIResponse, expect, type Page, test as base } from '@playwright/test'

import { Server, USERNAME } from './server.ts'

export { default as AxeBuilder } from '@axe-core/playwright'
export { expect, type Page }
export { USERNAME }

export const test = base.extend<{ server: Server }>({
  server: async ({}, use, testInfo) => {
    const server = new Server()
    try {
      await use(server)
      if (testInfo.status !== testInfo.expectedStatus && server.url) {
        await testInfo.attach('server log', { body: server.logs(), contentType: 'text/plain' })
      }
    } finally {
      server.remove()
    }
  },
})

const HEADERS = { 'X-Tankobox': '1' }

async function ok(response: APIResponse): Promise<unknown> {
  expect(response.ok(), `${response.url()} answered ${response.status()}`).toBe(true)
  return response.status() === 204 ? null : response.json()
}

/** Creates the admin account through the API, for tests that are not about doing that. */
export async function setUp(page: Page, server: Server): Promise<void> {
  const data = { code: server.setupCode(), username: USERNAME, password: server.password }
  await ok(await page.request.post(`${server.url}/api/setup`, { data, headers: HEADERS }))
}

export async function signIn(page: Page, server: Server): Promise<void> {
  const data = { username: USERNAME, password: server.password }
  await ok(await page.request.post(`${server.url}/api/login`, { data, headers: HEADERS }))
}

interface Job {
  library_id: number
  state: string
  failure_count: number
}

/** Adds the mounted folder as a library through the API, and waits for its first scan. */
export async function addLibrary(
  page: Page,
  server: Server,
  type: 'comics' | 'manga',
  timeout = 60_000,
): Promise<number> {
  const data = { name: 'Invented', type, path: 'comics' }
  const added = await page.request.post(`${server.url}/api/libraries`, { data, headers: HEADERS })
  const { id } = (await ok(added)) as { id: number }
  await expect
    .poll(
      async () => {
        const jobs = (await ok(await page.request.get(`${server.url}/api/jobs/latest-scans`))) as Job[]
        const job = jobs.find((j) => j.library_id === id)
        return job && `${job.state}, ${job.failure_count} failures`
      },
      { timeout, intervals: [500] },
    )
    .toBe('done, 0 failures')
  return id
}

/** The position the reader says it is at, such as "Page 2 of 5". */
export const where = (page: Page) => page.getByTestId('where')
