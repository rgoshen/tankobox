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
