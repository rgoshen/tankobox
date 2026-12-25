import { QueryClient } from '@tanstack/react-query'
import { expect, test, vi } from 'vitest'

import { comicQuery } from '../queries'
import { detail, json } from '../test/server'
import { saverFor } from './useProgress'

test('an answer still on its way does not replace what was just saved', async () => {
  const client = new QueryClient()
  const before = detail({ progress: null })
  const stored = {
    page: 3,
    finished: false,
    status: 'in_progress' as const,
    status_changed_at: null,
    last_read_at: '2026-05-01T00:00:00Z',
  }
  let late!: () => void
  vi.stubGlobal('fetch', (_: string, init: RequestInit) =>
    init.method === 'PUT'
      ? Promise.resolve(json(stored))
      : new Promise<Response>((resolve) => (late = () => resolve(json(before)))),
  )
  const { queryKey } = comicQuery(before.id)
  client.setQueryData(queryKey, before)
  // Asked before the save, and answered after it.
  const asked = client.fetchQuery({ ...comicQuery(before.id), staleTime: 0 }).catch(() => {})
  const saver = saverFor(before, client)

  saver.save(3, false, before.fingerprint!, 'r')
  saver.confirm()
  saver.leave()
  await vi.waitFor(() => expect(client.getQueryData(queryKey)?.progress).toEqual(stored))
  late()
  await asked

  expect(client.getQueryData(queryKey)?.progress).toEqual(stored)
})
