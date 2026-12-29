/** What is read from the server, and the keys it is cached under. */
import { type QueryClient, queryOptions } from '@tanstack/react-query'

import { api, ApiError } from './api'
import type { components } from './api-types'

export type Schemas = components['schemas']

export const meQuery = queryOptions({
  queryKey: ['me'],
  queryFn: ({ signal }) => api<Schemas['User']>('/api/me', { expect401: true, signal }),
  staleTime: Infinity,
})

export const setupQuery = queryOptions({
  queryKey: ['setup'],
  queryFn: ({ signal }) => api<Schemas['SetupStatus']>('/api/setup', { signal }),
  staleTime: 0,
})

/** Whether this browser is signed in, asked afresh. Throws if that can't be told. */
export async function isSignedIn(queryClient: QueryClient): Promise<boolean> {
  try {
    await queryClient.fetchQuery({ ...meQuery, staleTime: 0 })
    return true
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return false
    throw error
  }
}

export const aboutQuery = queryOptions({
  queryKey: ['about'],
  queryFn: ({ signal }) => api<Schemas['About']>('/api/about', { signal }),
})

export type Library = Schemas['Library']
export type Job = Schemas['JobWithFailures']
/** A job as events carry it. */
export type JobSummary = Omit<Job, 'failures'>
export type FolderList = Schemas['FolderList']
export type FolderCheck = Schemas['FolderCheck']

export const librariesQuery = queryOptions({
  queryKey: ['libraries'],
  queryFn: () => api<Library[]>('/api/libraries'),
})

/** Each library's latest scan, with what it could not read. */
export const scansQuery = queryOptions({
  queryKey: ['scans'],
  queryFn: () => api<Job[]>('/api/jobs/latest-scans'),
})

export const foldersQuery = (path: string) =>
  queryOptions({
    queryKey: ['folders', path],
    queryFn: ({ signal }) =>
      api<FolderList>(`/api/folders?path=${encodeURIComponent(path)}`, { signal }),
  })

// The server sends at most this many of a job's failures.
export const FAILURES_SENT = 50

export const isUnfinished = (job: JobSummary) =>
  job.state === 'queued' || job.state === 'running' || job.state === 'waiting'

export const comicQuery = (id: number) =>
  queryOptions({
    queryKey: ['comic', id],
    queryFn: ({ signal }) => api<Schemas['ComicDetail']>(`/api/comics/${id}`, { signal }),
  })
