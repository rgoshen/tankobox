import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, test, vi } from 'vitest'

import { useEvents } from './events'
import { scansQuery, librariesQuery } from './queries'
import { FakeEventSource } from './test/events'
import { job, library, Server } from './test/server'

function setHidden(hidden: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

async function watching(components = 1) {
  const server = new Server()
  server.libraries = [library()]
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  const views = Array.from({ length: components }, () =>
    renderHook(
      () => {
        useEvents()
        return {
          libraries: useQuery(librariesQuery).data,
          scans: useQuery(scansQuery).data,
        }
      },
      { wrapper },
    ),
  )
  const shown = () => views[0]!.result.current
  await waitFor(() => expect(shown().libraries).toHaveLength(1))
  await waitFor(() => expect(shown().scans).toEqual([]))
  return { server, views, shown }
}

test('one connection serves the whole app, and closes with its last user', async () => {
  const { views } = await watching(3)

  expect(FakeEventSource.instances).toHaveLength(1)
  views[0]!.unmount()
  views[1]!.unmount()
  expect(FakeEventSource.open).toHaveLength(1)
  views[2]!.unmount()
  expect(FakeEventSource.open).toHaveLength(0)
})

test('events change what is cached', async () => {
  const { shown } = await watching()
  const source = FakeEventSource.open[0]!

  act(() => source.send('library', library({ id: 2, name: 'Second' })))
  act(() => source.send('job', job({ id: 1 })))
  act(() => source.send('job', job({ id: 2, library_id: 2 })))

  await waitFor(() => expect(shown().libraries?.map((l) => l.name)).toEqual(['Shelf', 'Second']))
  expect(shown().scans?.map((j) => j.id)).toEqual([2, 1])

  act(() => source.send('library', { id: 1, removed: true }))
  act(() => source.send('job', { id: 1, removed: true }))

  await waitFor(() => expect(shown().libraries?.map((l) => l.name)).toEqual(['Second']))
  expect(shown().scans?.map((j) => j.id)).toEqual([2])
})

test('only each library’s latest scan is cached, and other jobs cost nothing', async () => {
  const { server, shown } = await watching()
  const source = FakeEventSource.open[0]!
  act(() => source.send('job', job({ id: 500 })))
  await waitFor(() => expect(shown().scans?.map((j) => j.id)).toEqual([500]))
  const asked = server.requests.length

  act(() => {
    for (let id = 501; id <= 625; id++) {
      const ended = { state: 'done_with_errors', failure_count: 1 } as const
      source.send('job', job({ id, kind: 'cover', ...ended }))
    }
    for (let id = 700; id < 810; id++) source.send('job', job({ id, library_id: 2 }))
    // An older scan of the first library says something late.
    source.send('job', job({ id: 4, state: 'done' }))
  })

  await waitFor(() => expect(shown().scans?.map((j) => j.id)).toEqual([809, 500]))
  expect(server.requests).toHaveLength(asked)
})

test('live updates stop in a hidden tab and catch up when shown', async () => {
  const { server, shown } = await watching()

  setHidden(true)
  expect(FakeEventSource.open).toHaveLength(0)

  server.libraries = [library({ comic_count: 13 })]
  setHidden(false)

  expect(FakeEventSource.open).toHaveLength(1)
  await waitFor(() => expect(shown().libraries?.[0]?.comic_count).toBe(13))
})

test('a tab opened in the background waits until it is shown', async () => {
  Object.defineProperty(document, 'hidden', { configurable: true, value: true })
  await watching()

  expect(FakeEventSource.instances).toHaveLength(0)
  setHidden(false)
  expect(FakeEventSource.open).toHaveLength(1)
})

describe('when live updates fail', () => {
  test('it polls every 5 seconds until the stream is back', async () => {
    const { server, shown } = await watching()
    vi.useFakeTimers()

    act(() => FakeEventSource.open[0]!.onerror?.())
    server.libraries = [library({ comic_count: 20 })]
    await act(() => vi.advanceTimersByTimeAsync(5000))
    // What was fetched is shown on the next tick.
    await act(() => vi.advanceTimersByTimeAsync(10))

    expect(shown().libraries?.[0]?.comic_count).toBe(20)
    act(() => FakeEventSource.open.at(-1)!.onopen?.())
    await act(() => vi.advanceTimersByTimeAsync(100))
    const asked = server.sent('GET', '/api/libraries').length
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    expect(server.sent('GET', '/api/libraries')).toHaveLength(asked)
  })

  test('each failure waits longer before the next try', async () => {
    await watching()
    vi.useFakeTimers()
    const fail = async (wait: number) => {
      const before = FakeEventSource.instances.length
      act(() => FakeEventSource.open[0]!.onerror?.())
      expect(FakeEventSource.open).toHaveLength(0)
      await act(() => vi.advanceTimersByTimeAsync(wait - 1))
      expect(FakeEventSource.instances).toHaveLength(before)
      await act(() => vi.advanceTimersByTimeAsync(1))
      expect(FakeEventSource.instances).toHaveLength(before + 1)
    }

    await fail(1000)
    await fail(2000)
    await fail(4000)
    // However long it goes on, no wait is longer than a minute.
    for (let n = 0; n < 5; n++) {
      act(() => FakeEventSource.open[0]!.onerror?.())
      await act(() => vi.advanceTimersByTimeAsync(60_000))
    }
    await fail(60_000)
  })

  test('nothing polls in a hidden tab', async () => {
    const { server } = await watching()
    vi.useFakeTimers()
    act(() => FakeEventSource.open[0]!.onerror?.())

    setHidden(true)
    const asked = server.requests.length
    await act(() => vi.advanceTimersByTimeAsync(120_000))

    expect(server.requests).toHaveLength(asked)
    expect(FakeEventSource.open).toHaveLength(0)
  })
})

describe('while a scan runs', () => {
  async function running() {
    const world = await watching()
    const source = FakeEventSource.open[0]!
    const send = (...sent: Parameters<typeof job>[0][]) =>
      act(() => sent.forEach((changes) => source.send('job', job(changes))))
    const cached = () => world.shown().scans?.map((j) => [j.id, j.state])
    send({ id: 1 })
    await waitFor(() => expect(cached()).toEqual([[1, 'running']]))
    return { ...world, send, cached }
  }

  test.each(['queued', 'cancelled'] as const)('a %s one behind it does not hide it', async (state) => {
    const { send, cached } = await running()

    send({ id: 2, state }, { id: 1, done: 5, total: 10 })

    await waitFor(() => expect(cached()).toEqual([[1, 'running']]))
  })

  test('the next one appears when it ends', async () => {
    const { server, send, cached } = await running()
    send({ id: 2, state: 'queued' })
    server.jobs = [job({ id: 2, state: 'queued' }), job({ id: 1, state: 'done' })]

    send({ id: 1, state: 'done' })

    await waitFor(() => expect(cached()).toEqual([[2, 'queued']]))
  })

  test('it replaces a newer one that was heard of first', async () => {
    const { server, send, cached } = await running()
    server.jobs = [job({ id: 3, state: 'queued' })]
    send({ id: 1, state: 'done' })
    send({ id: 3, state: 'queued' })
    await waitFor(() => expect(cached()).toEqual([[3, 'queued']]))

    send({ id: 2, state: 'running' })

    await waitFor(() => expect(cached()).toEqual([[2, 'running']]))
  })
})
