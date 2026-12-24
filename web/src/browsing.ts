/** A library's comics as a long list: what the address says of it, fetching the part that is
 * on screen, and keeping it current during scans. */
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import { api } from './api'
import { librariesQuery, type Schemas, scansQuery } from './queries'

export type ComicItem = Schemas['ComicItem']
export type Sort = Schemas['Sort']
export type Order = Schemas['Order']
export type Status = Schemas['Status']
export type SeriesGroup = Schemas['SeriesGroup']
export type View = 'covers' | 'list' | 'series'

export const SORTS: Sort[] = ['series', 'title', 'added', 'last_read', 'status_changed']
/** The sorts by a time, which go from oldest or newest rather than from A to Z. */
export const TIME_SORTS: Sort[] = ['added', 'last_read', 'status_changed']
export const STATUSES: Status[] = ['unread', 'in_progress', 'read', 'missing', 'unreadable']

/** As the server does without being asked. */
export const defaultOrder = (sort: Sort): Order =>
  TIME_SORTS.includes(sort) ? 'desc' : 'asc'

/** One of the sorts a list is in, and which way round. */
export interface SortBy {
  sort: Sort
  order: Order
}

/** The sorts an address says, the main one first. `sort` and `order` are lists with commas,
 * the n-th order going with the n-th sort, which goes its usual way without one. An order
 * alone turns the series sort, as older addresses have it. None is the library's own order. */
export function readSorts({ sort, order }: Pick<BrowseSearch, 'sort' | 'order'>): SortBy[] {
  const orders = order?.split(',') ?? []
  const said = sort?.split(',') ?? (oneOf<Order>(orders[0], ['asc', 'desc']) ? ['series'] : [])
  const sorts: SortBy[] = []
  said.forEach((word, place) => {
    const found = oneOf(word, SORTS)
    if (!found || sorts.some((by) => by.sort === found)) return
    const way = oneOf<Order>(orders[place], ['asc', 'desc']) ?? defaultOrder(found)
    sorts.push({ sort: found, order: way })
  })
  return sorts
}

/** How an address says these sorts: the orders only if one is not as its sort goes anyway. */
export function writeSorts(sorts: SortBy[]): Pick<BrowseSearch, 'sort' | 'order'> {
  const usual = sorts.every((by) => by.order === defaultOrder(by.sort))
  return {
    sort: sorts.map((by) => by.sort).join() || undefined,
    order: usual ? undefined : sorts.map((by) => by.order).join(),
  }
}

/** The sorts after a press on a header, which goes from unsorted to up, to down and back.
 * The others stay as they are, and one that is added comes last. */
export function pressed(sorts: SortBy[], sort: Sort): SortBy[] {
  const now = sorts.find((by) => by.sort === sort)
  if (!now) return [...sorts, { sort, order: 'asc' }]
  if (now.order === 'desc') return sorts.filter((by) => by !== now)
  return sorts.map((by) => (by === now ? { sort, order: 'desc' } : by))
}

/** What the address can say. What goes without saying is left out of it. */
export interface BrowseSearch {
  q?: string
  /** See `readSorts`. */
  sort?: string
  order?: string
  status?: Status
  view?: Exclude<View, 'covers'>
  /** The series whose comics are shown; "" for those with none. */
  series?: string
}

const oneOf = <T extends string>(value: unknown, allowed: readonly T[]) =>
  allowed.find((one) => one === value)

// The router reads "1984" in an address as a number.
const words = (value: unknown) =>
  typeof value === 'string' || typeof value === 'number' ? String(value) : undefined

export function readSearch(search: Record<string, unknown>): BrowseSearch {
  return {
    q: words(search.q)?.slice(0, 200) || undefined,
    ...writeSorts(readSorts({ sort: words(search.sort), order: words(search.order) })),
    status: oneOf(search.status, STATUSES),
    view: oneOf(search.view, ['list', 'series'] as const),
    series: words(search.series)?.slice(0, 1000),
  }
}

// The most the server gives at once.
export const PAGE = 200

interface Listing<T> {
  total: number
  items: T[]
}

/** A list fetched a page at a time, as its items come into view.
 *
 * Pages are asked for by offset. So a comic that a scan adds above the view moves all that
 * follows it along one place, including what is under the focus.
 */
export function usePaged<T>(
  key: readonly unknown[],
  path: string,
  identity: (item: T) => unknown,
) {
  const client = useQueryClient()
  const [wanted, setWanted] = useState([0])
  const onRangeChange = useCallback((first: number, last: number, active: number) => {
    // The first page gives the total, and the one with the focused item must stay.
    const pages = new Set([0, Math.floor(active / PAGE)])
    for (let page = Math.floor(first / PAGE); page <= last / PAGE; page++) pages.add(page)
    const next = [...pages].sort((a, b) => a - b)
    setWanted((now) => (now.join() === next.join() ? now : next))
  }, [])

  const results = useQueries({
    queries: wanted.map((page) => ({
      queryKey: [...key, page],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        api<Listing<T>>(`${path}&offset=${page * PAGE}&limit=${PAGE}`, { signal }),
    })),
  })

  // The list can change between requests, so the newest answer says how long it is, and an
  // item that is on two pages is shown only once.
  let newest = 0
  let total: number | undefined
  const items = new Map<number, T>()
  const holder = new Map<unknown, number>()
  const doubled: { id: unknown; pages: number[] }[] = []
  results.forEach(({ data, dataUpdatedAt }, at) => {
    if (!data) return
    if (dataUpdatedAt >= newest) {
      newest = dataUpdatedAt
      total = data.total
    }
    data.items.forEach((item, n) => {
      const id = identity(item)
      const page = wanted[at]!
      const other = holder.get(id)
      if (other !== undefined) {
        doubled.push({ id, pages: [other, page] })
        return
      }
      holder.set(id, page)
      items.set(page * PAGE + n, item)
    })
  })

  // An item on two pages means the list moved between their answers, leaving one out: ask for
  // both again, but only once, in case the answers stay as they are.
  const chased = useRef(new Set<unknown>())
  useEffect(() => {
    const still = new Set(doubled.map(({ id }) => id))
    for (const id of chased.current) if (!still.has(id)) chased.current.delete(id)
    const pages = new Set(
      doubled.filter(({ id }) => !chased.current.has(id)).flatMap((twice) => twice.pages),
    )
    for (const { id } of doubled) chased.current.add(id)
    for (const page of pages) {
      void client.invalidateQueries({ queryKey: [...key, page], exact: true })
    }
  })

  return {
    total,
    /** Changes when what `total` and `getItem` say may have. */
    stamp: `${JSON.stringify(key)} ${wanted.join()} ${results.map((r) => r.dataUpdatedAt).join()}`,
    getItem: (index: number) => items.get(index),
    onRangeChange,
    error: results.find((result) => result.error)?.error,
    /** Whether an item is missing because its page could not be fetched. */
    failed: (index: number) => !!results[wanted.indexOf(Math.floor(index / PAGE))]?.isError,
    retry: () => {
      for (const result of results) if (result.isError) void result.refetch()
    },
  }
}

interface Answer<T> {
  list: string
  order: string
  stamp: string
  total: number
  getItem: (index: number) => T | undefined
}

/** What to show of a list whose order can change: while it is on its way in a new order, the
 * answer in the last one. `list` names what is in the list and `order` the order asked for.
 * The answer says which order it is in, and whether it is being waited past. */
export function useLastAnswer<T>(
  list: string,
  order: string,
  paged: Pick<ReturnType<typeof usePaged<T>>, 'total' | 'stamp' | 'getItem' | 'error'>,
) {
  const [last, setLast] = useState<Answer<T>>()
  const { total, stamp, getItem, error } = paged
  if (total !== undefined) {
    if (last?.stamp !== stamp) setLast({ list, order, stamp, total, getItem })
  } else if (last && (last.list !== list || error)) {
    // Another list, or one that failed, is not to come back to what was here.
    setLast(undefined)
  } else if (last) {
    return { total: last.total, getItem: last.getItem, order: last.order, busy: true }
  }
  return { total, getItem, order, busy: false }
}

const AT_MOST_EVERY_MS = 2000
const WHILE_FETCHING_MS = 500

/** Fetches what is shown of a library again when a scan of it moves on, but not more than
 * about once in two seconds. Only what is on screen is fetched. */
export function useScanRefresh(libraryId: number): void {
  const client = useQueryClient()
  const scans = useQuery(scansQuery)
  const libraries = useQuery(librariesQuery)
  const job = scans.data?.find((j) => j.library_id === libraryId)
  const library = libraries.data?.find((l) => l.id === libraryId)
  const version = scans.data && `${job?.id} ${job?.state} ${job?.done} ${library?.comic_count}`

  const seen = useRef<string>(undefined)
  const owed = useRef<ReturnType<typeof setTimeout>>(undefined)
  const last = useRef(0)

  useEffect(() => {
    if (version === undefined || version === seen.current) return
    const first = seen.current === undefined
    seen.current = version
    if (first || owed.current !== undefined) return
    const queryKey = ['browse', libraryId]
    const refresh = () => {
      // An answer already on its way may be from before what was just heard.
      if (client.isFetching({ queryKey })) {
        owed.current = setTimeout(refresh, WHILE_FETCHING_MS)
        return
      }
      owed.current = undefined
      last.current = Date.now()
      void client.invalidateQueries({ queryKey })
    }
    owed.current = setTimeout(refresh, Math.max(0, last.current + AT_MOST_EVERY_MS - Date.now()))
  }, [version, libraryId, client])

  useEffect(
    () => () => {
      clearTimeout(owed.current)
      owed.current = undefined
    },
    [],
  )
}
