/** What is read from the server, and the keys it is cached under. */
import { queryOptions } from '@tanstack/react-query'

import { api } from './api'
import type { components } from './api-types'

export type Schemas = components['schemas']

export const meQuery = queryOptions({
  queryKey: ['me'],
  queryFn: () => api<Schemas['User']>('/api/me', { expect401: true }),
  staleTime: Infinity,
})

export const setupQuery = queryOptions({
  queryKey: ['setup'],
  queryFn: () => api<Schemas['SetupStatus']>('/api/setup'),
  staleTime: 0,
})

export type Library = Schemas['Library']
export type Job = Schemas['JobWithFailures']
/** A job as events carry it. */
export type JobSummary = Omit<Job, 'failures'>
export type FolderList = Schemas['FolderList']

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
