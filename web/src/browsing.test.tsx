import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { expect, test, vi } from 'vitest'

import { PAGE, usePaged } from './browsing'
import { json } from './test/server'

interface Item {
  id: number
}

/** A page of items numbered by where they are, unless the answer says otherwise. */
const page = (offset: number, total = 2 * PAGE, ids?: number[]) => ({
  total,
  items: (ids ?? Array.from({ length: PAGE }, (_, n) => offset + n)).map((id) => ({ id })),
})

function paged(answer: (offset: number) => Response, client = new QueryClient()) {
  client.setDefaultOptions({ queries: { retry: false, staleTime: Infinity } })
  const asked: number[] = []
  vi.stubGlobal('fetch', (url: string) => {
    const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset'))
    asked.push(offset)
    return Promise.resolve(answer(offset))
  })
  const { result } = renderHook(
    () => usePaged<Item>(['things'], '/api/things?', (item) => item.id),
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  )
  const show = (first: number, last: number) =>
    act(() => result.current.onRangeChange(first, last, first))
  return { result, asked, show, client }
}

test('the newest answer says how long the list is, whichever page it is', async () => {
  const client = new QueryClient()
  // The second page was answered before the first, which is from after a scan.
  client.setQueryData(['things', 0], page(0, 500), { updatedAt: 2000 })
  client.setQueryData(['things', 1], page(PAGE, 400), { updatedAt: 1000 })
  const { result, show } = paged(() => json(page(0)), client)

  show(0, 2 * PAGE - 1)

  await waitFor(() => expect(result.current.getItem(PAGE)).toBeDefined())
  expect(result.current.total).toBe(500)
})

test('a page that could not be fetched is told apart, and can be asked for again', async () => {
  let fail = true
  const { result, asked, show } = paged((offset) =>
    offset === PAGE && fail ? json({ detail: 'Broken.' }, 500) : json(page(offset)),
  )
  await waitFor(() => expect(result.current.total).toBe(2 * PAGE))

  show(PAGE, PAGE + 20)

  await waitFor(() => expect(result.current.error).toBeTruthy())
  expect(result.current.failed(PAGE + 5)).toBe(true)
  expect(result.current.failed(5)).toBe(false)

  fail = false
  act(() => result.current.retry())

  await waitFor(() => expect(result.current.getItem(PAGE + 5)).toEqual({ id: PAGE + 5 }))
  expect(result.current.error).toBeFalsy()
  expect(asked).toEqual([0, PAGE, PAGE])
})

test('the first page can be asked for again too', async () => {
  let fail = true
  const { result } = paged((offset) =>
    fail ? json({ detail: 'Broken.' }, 500) : json(page(offset)),
  )
  await waitFor(() => expect(result.current.error).toBeTruthy())

  fail = false
  act(() => result.current.retry())

  await waitFor(() => expect(result.current.total).toBe(2 * PAGE))
})

// The last comic of the first page, pushed on to the second between the two answers.
const twice = () => [PAGE - 1, ...Array.from({ length: PAGE - 1 }, (_, n) => PAGE + n)]

test('pages that hold the same comic are fetched again', async () => {
  let first = true
  const { result, asked, show } = paged((offset) => {
    if (offset === PAGE && first) {
      first = false
      return json(page(PAGE, 2 * PAGE, twice()))
    }
    return json(page(offset))
  })
  await waitFor(() => expect(result.current.total).toBeDefined())

  show(PAGE - 10, PAGE + 10)

  await waitFor(() => expect(result.current.getItem(PAGE)).toEqual({ id: PAGE }))
  await waitFor(() => expect(asked).toEqual([0, PAGE, 0, PAGE]))
})

test('a comic that stays on two pages is not chased for ever', async () => {
  const { result, asked, show } = paged((offset) =>
    json(offset === PAGE ? page(PAGE, 2 * PAGE, twice()) : page(offset)),
  )
  await waitFor(() => expect(result.current.total).toBeDefined())

  show(PAGE - 10, PAGE + 10)
  await waitFor(() => expect(asked).toHaveLength(4))
  await act(() => new Promise((done) => setTimeout(done, 100)))

  expect(asked).toEqual([0, PAGE, 0, PAGE])
  expect(result.current.getItem(PAGE - 1)).toEqual({ id: PAGE - 1 })
  expect(result.current.getItem(PAGE)).toBeUndefined()
})
