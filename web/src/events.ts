/** Live updates from the server, written into what TanStack Query has cached.
 *
 * One connection serves the whole app. A browser allows only a few to one plain-HTTP server,
 * so it is closed while the tab is hidden, and what was missed is read again on return. While
 * it is down, the same things are polled, and it is tried again after ever longer waits.
 */
import { type QueryClient, type QueryKey, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import {
  FAILURES_SENT,
  isUnfinished,
  type Job,
  jobsQuery,
  type JobSummary,
  librariesQuery,
  type Library,
} from './queries'

const POLL_MS = 5000
const FIRST_RETRY_MS = 1000
const LONGEST_RETRY_MS = 60_000

type Removed = { id: number; removed: true }

/** Changes a cached list. If it is being fetched, the answer may be older than the event, so
 * it is fetched again instead. */
function change<T>(client: QueryClient, key: QueryKey, update: (old: T[]) => T[]): void {
  if (client.getQueryState(key)?.fetchStatus === 'fetching') {
    void client.invalidateQueries({ queryKey: key })
    return
  }
  client.setQueryData<T[]>(key, (old) => old && update(old))
}

function onLibrary(client: QueryClient, sent: Library | Removed): void {
  change<Library>(client, librariesQuery.queryKey, (old) => {
    const others = old.filter((library) => library.id !== sent.id)
    return 'removed' in sent ? others : [...others, sent].sort((a, b) => a.id - b.id)
  })
}

function onJob(client: QueryClient, sent: JobSummary | Removed): void {
  let missing = false
  change<Job>(client, jobsQuery.queryKey, (old) => {
    const others = old.filter((job) => job.id !== sent.id)
    if ('removed' in sent) return others
    const failures = old.find((job) => job.id === sent.id)?.failures ?? []
    // Events don't carry what failed.
    missing = !isUnfinished(sent) && failures.length < Math.min(sent.failure_count, FAILURES_SENT)
    return [...others, { ...sent, failures }].sort((a, b) => b.id - a.id)
  })
  if (missing) void client.invalidateQueries({ queryKey: jobsQuery.queryKey })
}

function connect(client: QueryClient): () => void {
  let source: EventSource | undefined
  let retry: ReturnType<typeof setTimeout> | undefined
  let poll: ReturnType<typeof setInterval> | undefined
  let wait = FIRST_RETRY_MS

  const catchUp = () => {
    void client.invalidateQueries({ queryKey: librariesQuery.queryKey })
    void client.invalidateQueries({ queryKey: jobsQuery.queryKey })
  }
  const stopPolling = () => {
    clearInterval(poll)
    poll = undefined
  }
  const open = () => {
    const opened = new EventSource('/api/events')
    source = opened
    opened.onopen = () => {
      wait = FIRST_RETRY_MS
      stopPolling()
      catchUp()
    }
    opened.onerror = () => {
      // The browser gives up on some failures and not on others, so it is always done here.
      opened.close()
      poll ??= setInterval(catchUp, POLL_MS)
      retry = setTimeout(open, wait)
      wait = Math.min(wait * 2, LONGEST_RETRY_MS)
    }
    opened.addEventListener('library', (event: MessageEvent<string>) =>
      onLibrary(client, JSON.parse(event.data) as Library | Removed),
    )
    opened.addEventListener('job', (event: MessageEvent<string>) =>
      onJob(client, JSON.parse(event.data) as JobSummary | Removed),
    )
  }
  const close = () => {
    source?.close()
    clearTimeout(retry)
    stopPolling()
  }
  const onVisibility = () => {
    close()
    if (document.hidden) return
    wait = FIRST_RETRY_MS
    catchUp()
    open()
  }

  document.addEventListener('visibilitychange', onVisibility)
  if (!document.hidden) open()
  return () => {
    document.removeEventListener('visibilitychange', onVisibility)
    close()
  }
}

const connections = new WeakMap<QueryClient, { users: number; close: () => void }>()

/** Keeps libraries and jobs current for as long as anything that uses this is shown. */
export function useEvents(): void {
  const client = useQueryClient()
  useEffect(() => {
    const connection = connections.get(client) ?? { users: 0, close: connect(client) }
    connections.set(client, connection)
    connection.users++
    return () => {
      if (--connection.users > 0) return
      connection.close()
      connections.delete(client)
    }
  }, [client])
}
