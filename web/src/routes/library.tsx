import { useQuery } from '@tanstack/react-query'
import {
  Link,
  useLocation,
  useNavigate,
  useParams,
  useRouter,
  useSearch,
} from '@tanstack/react-router'
import { type ReactNode, type Ref, type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

import {
  type BrowseSearch,
  type ComicItem,
  defaultOrder,
  type Order,
  pressed,
  readSorts,
  type Sort,
  type SortBy,
  SORTS,
  TIME_SORTS,
  type SeriesGroup,
  type Status,
  STATUSES,
  useLastAnswer,
  usePaged,
  useScanRefresh,
  type View,
  writeSorts,
} from '../browsing'
import { ComicList, type ListItem } from '../components/ComicList'
import { CoverGrid, type CoverItem } from '../components/CoverGrid'
import { allSortsHeaded, type Measures, rem, useRuler } from '../components/listColumns'
import { LibraryCard } from '../components/LibraryCard'
import { Heading, Loading, NothingHere } from '../components/Page'
import { Results } from '../components/Results'
import { SearchBox } from '../components/SearchBox'
import { names } from '../names'
import { aboutQuery, librariesQuery, scansQuery, type Library } from '../queries'
import { errorText, strings } from '../strings'

const text = strings.libraries
const browse = strings.browse

export function Libraries() {
  const libraries = useQuery(librariesQuery)
  const scans = useQuery(scansQuery)
  // Only of interest once it is there, so nothing is said while it loads or if it fails.
  const about = useQuery(aboutQuery)
  const error = libraries.error ?? scans.error
  const focusHeading = () => document.querySelector<HTMLElement>('main h1')?.focus()

  return (
    <>
      <Heading>{text.title}</Heading>
      {error && (
        <p className="error" role="alert">
          {errorText(error)}
        </p>
      )}
      {libraries.isPending && <Loading />}
      {libraries.data?.length === 0 && <p>{text.none}</p>}
      {libraries.data?.map((library) => (
        <LibraryCard
          key={library.id}
          library={library}
          job={scans.data?.find((job) => job.library_id === library.id)}
          onRemoved={focusHeading}
        />
      ))}
      {libraries.data && (
        <p>
          <Link to="/add" className="button">
            {text.add}
          </Link>
        </p>
      )}
      <p className="hint about">
        {about.data && `${strings.about(about.data.version)} · `}
        <a href={strings.sourceUrl}>{strings.source}</a>
      </p>
    </>
  )
}

/** One library's comics. */
export function LibraryPage() {
  const { libraryId } = useParams({ strict: false })
  const libraries = useQuery(librariesQuery)
  if (libraries.isPending) return <Loading />
  const library = libraries.data?.find((l) => String(l.id) === libraryId)
  if (library) return <Browse key={library.id} library={library} />
  if (libraries.data) return <NothingHere />
  return (
    <p className="error" role="alert">
      {errorText(libraries.error)}
    </p>
  )
}

const cover = (id: number | null, fingerprint: string | null) =>
  id === null || fingerprint === null ? null : `/api/comics/${id}/cover?v=${fingerprint}`

function itemOf(comic: ComicItem, manga: boolean): ListItem {
  const { title, detail, series, numbering } = names(comic, manga)
  const problem =
    comic.file_status === 'missing'
      ? browse.missing
      : comic.file_status === 'unreadable'
        ? browse.unreadable
        : undefined
  const { progress } = comic
  const status = progress?.status ?? 'unread'
  // Where the person left off, which a cover says in words as well as by its icon.
  const at =
    status === 'in_progress' && progress
      ? browse.onPage(progress.page + 1, comic.page_count)
      : undefined
  const read = status === 'read' ? browse.read : at
  const badge = {
    status,
    words:
      at ??
      (status === 'unread'
        ? browse.statuses.unread
        : comic.read_count
          ? strings.comic.readTimes(comic.read_count)
          : browse.read),
    count: status === 'read' ? comic.read_count : undefined,
    part: progress && comic.page_count ? (progress.page + 1) / comic.page_count : undefined,
    quiet: !!at && !problem,
  }
  return {
    href: `/comics/${comic.id}`,
    title,
    detail,
    series,
    numbering,
    pages: comic.page_count === null ? undefined : browse.pages(comic.page_count),
    status: problem ?? at,
    badge,
    state: problem ?? read ?? browse.statuses.unread,
    statusChanged: progress?.status_changed_at ?? null,
    lastRead: progress?.last_read_at || null,
    added: comic.added_at,
    problem: !!problem,
    // A missing comic's file is gone: a cover is stored already, or never will be.
    retry: comic.file_status !== 'missing',
    cover: cover(comic.id, comic.fingerprint),
  }
}

const address = (values: Record<string, string | number | undefined>) =>
  new URLSearchParams(
    Object.entries(values).flatMap(([name, value]) =>
      value === undefined ? [] : [[name, String(value)]],
    ),
  ).toString()

/** How wide the page is in rem, and 0 until it is known. Watching its size tells of a change
 * of text size too, as that changes its height. */
function useWidth(element: RefObject<HTMLElement | null>) {
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const measure = () => setWidth(element.current!.clientWidth / rem())
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element.current!)
    return () => observer.disconnect()
  }, [element])
  return width
}

/** The boxes that sort. Should they go while one has the focus, `standIn` takes it. */
function SortBoxes({
  standIn,
  children,
}: {
  standIn: RefObject<HTMLElement | null>
  children: ReactNode
}) {
  const boxes = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const here = boxes.current!
    const beside = standIn.current
    // Run before the boxes are taken out, while the focus is still where it was.
    return () => {
      if (here.contains(document.activeElement)) beside?.focus({ preventScroll: true })
    }
  }, [standIn])
  return (
    <div ref={boxes} className="sort-boxes">
      {children}
    </div>
  )
}

/** What is asked of the server. Each sort and its order is a value of its own. With more than
 * one, every order is said, and how many minutes ahead of UTC this clock is, by which days are
 * told apart. */
function comicsQuery(shown: Record<string, string | number | undefined>, sorts: SortBy[]) {
  // With none, the library's own order, which is by series.
  const asked = sorts.length ? sorts : [{ sort: 'series' as const, order: 'asc' as const }]
  const query = new URLSearchParams(address(shown))
  for (const { sort } of asked) query.append('sort', sort)
  if (asked.length > 1 || asked[0]!.order !== defaultOrder(asked[0]!.sort)) {
    for (const { order } of asked) query.append('order', order)
  }
  // `getTimezoneOffset` counts the other way. This is the offset of today, so where clocks
  // change, a comic near midnight from the other half of the year may count as the next day's,
  // which is accepted.
  if (asked.length > 1) query.set('utc_offset', String(-new Date().getTimezoneOffset()))
  return query.toString()
}

interface ComicsProps extends ShownProps {
  /** The press on this sort's header. */
  onSort: (sort: Sort) => void
  measures: Measures
  /** Whether the list asked for could not be had, which leaves no header to sort by. */
  onFailed: (failed: boolean) => void
}

interface ShownProps {
  library: Library
  search: BrowseSearch
  /** Names the history entry, for the grid to remember its place by. */
  entry: string | undefined
  onClear: () => void
}

function Browse({ library }: { library: Library }) {
  const search: BrowseSearch = useSearch({ strict: false })
  const navigate = useNavigate()
  const searchBox = useRef<HTMLInputElement>(null)
  const viewBox = useRef<HTMLSelectElement>(null)
  const page = useRef<HTMLDivElement>(null)
  const width = useWidth(page)
  const [measures, ruler] = useRuler()
  // None once the page is left.
  const entry = useLocation({
    select: (at) => (at.pathname.startsWith('/libraries/') ? at.state.__TSR_key : undefined),
  })
  useScanRefresh(library.id)

  // Changing how the list is shown leaves no step to go back through.
  const change = useCallback(
    (changes: BrowseSearch) =>
      void navigate({
        to: '/libraries/$libraryId',
        params: { libraryId: String(library.id) },
        search: (old: BrowseSearch) => ({ ...old, ...changes }),
        replace: true,
      }),
    [navigate, library.id],
  )
  const onSearch = useCallback((q: string) => change({ q: q || undefined }), [change])

  const { q, status, series, view = 'covers' } = search
  const sorts = readSorts(search)
  const main = sorts[0]
  const orders = main && TIME_SORTS.includes(main.sort) ? browse.times : browse.names
  const groups = view === 'series' && series === undefined
  // What a press on a header did, for a screen reader. Kept with the sorts it was said of, so
  // that it is gone once they change by another way.
  const [said, setSaid] = useState({ of: '', text: '' })
  const sortedBy = (next: SortBy[]) => change(writeSorts(next))
  // A second press can come before the first is drawn, and works from what the first asked.
  const newest = useRef(sorts)
  const drawn = JSON.stringify(sorts)
  useLayoutEffect(() => {
    newest.current = JSON.parse(drawn) as SortBy[]
  }, [drawn])
  const onSort = (sort: Sort) => {
    const next = pressed(newest.current, sort)
    newest.current = next
    const words = next.map((by) => `${browse.sorts[by.sort]} ${browse.ways[by.order]}`)
    setSaid({
      of: JSON.stringify(next),
      text: next.length ? browse.sortedBy(words) : browse.unsorted,
    })
    sortedBy(next)
  }
  // Set while a list that failed leaves no headers, so that the boxes can ask for another.
  const [failed, setFailed] = useState(false)
  // In the list the headers sort, and the boxes are needed only where one of them has no room.
  // Not until the width is known, which is before anything is painted.
  const headed = view === 'list' && !failed && allSortsHeaded(width, measures)
  const shown: ShownProps = {
    library,
    search,
    entry,
    onClear: () => {
      change({ q: undefined, status: undefined })
      // The button goes with the message.
      searchBox.current?.focus()
    },
  }

  return (
    <div ref={page} className="browse">
      {ruler}
      {series !== undefined && (
        <p>
          <Link
            className="tap"
            to="/libraries/$libraryId"
            params={{ libraryId: String(library.id) }}
            search={{ q, view: 'series', sort: search.sort, order: search.order }}
          >
            {browse.allSeries}
          </Link>
        </p>
      )}
      <Heading>{series === undefined ? library.name : series || browse.noSeries}</Heading>
      {library.status === 'offline' && <p className="obi padded">{strings.library.offline}</p>}

      <div className="controls">
        <SearchBox ref={searchBox} value={q ?? ''} onSearch={onSearch} />
        <Choice
          ref={viewBox}
          label={browse.view}
          value={view}
          choices={(['covers', 'list', 'series'] as const).map((v) => [v, browse.views[v]])}
          onChange={(value) =>
            change({
              view: value === 'covers' ? undefined : (value as Exclude<View, 'covers'>),
              series: value === 'series' ? undefined : series,
            })
          }
        />
        {/* The list of series has no order or filter of its own. */}
        {!groups && width > 0 && !headed && (
          <SortBoxes standIn={viewBox}>
            {/* They show the main sort, and a choice in one leaves only that sort. */}
            <Choice
              label={browse.sort}
              value={main?.sort ?? ''}
              choices={[
                ['', browse.libraryOrder],
                ...SORTS.map((value): [string, string] => [value, browse.sorts[value]]),
              ]}
              onChange={(value) => {
                const sort = value as Sort | ''
                sortedBy(sort ? [{ sort, order: defaultOrder(sort) }] : [])
              }}
            />
            <Choice
              label={browse.order}
              value={main?.order ?? 'asc'}
              disabled={!main}
              choices={(['asc', 'desc'] as const).map((value) => [value, orders[value]])}
              onChange={(value) => sortedBy([{ sort: main!.sort, order: value as Order }])}
            />
          </SortBoxes>
        )}
        {!groups && (
            <Choice
              label={browse.status}
              value={status ?? ''}
              choices={[
                ['', browse.all],
                ...STATUSES.map((value): [string, string] => [value, browse.statuses[value]]),
              ]}
              onChange={(value) => change({ status: (value || undefined) as Status | undefined })}
            />
        )}
      </div>

      <p role="status" className="visually-hidden" data-testid="sorting">
        {said.of === JSON.stringify(sorts) ? said.text : ''}
      </p>

      {groups ? (
        <SeriesShown {...shown} />
      ) : (
        <ComicsShown {...shown} measures={measures} onSort={onSort} onFailed={setFailed} />
      )}
    </div>
  )
}

function ComicsShown(props: ComicsProps) {
  const { library, search, entry, onClear, onSort, measures, onFailed } = props
  const navigate = useNavigate()
  const focusRef = useRef<Sort | 'row'>(undefined)
  const { q, status, series, view } = search
  const sorts = readSorts(search)
  const query = comicsQuery({ library: library.id, q, series, status }, sorts)
  const paged = usePaged<ComicItem>(
    ['browse', library.id, 'comics', query],
    `/api/comics?${query}`,
    (comic) => comic.id,
  )
  const manga = library.type === 'manga'
  // Sorting anew leaves the list as it is until the answer is in, headers and all.
  const last = useLastAnswer(
    JSON.stringify([library.id, q, series, status, view]),
    query,
    paged,
  )
  const stuck = last.total === undefined && !!paged.error
  const back = last.total !== undefined
  // Neither, while the next is on its way: the boxes stay until a list is here.
  useEffect(() => {
    if (stuck || back) onFailed(stuck)
  }, [stuck, back, onFailed])

  return (
    <Results
      asked={address({ q, status, series })}
      total={last.total}
      error={paged.error}
      onRetry={paged.retry}
      count={strings.library.comics}
      none={
        series === undefined
          ? undefined
          : series
            ? browse.noneInSeries
            : browse.noneWithoutSeries
      }
      filtered={!!q || !!status}
      onClear={onClear}
    >
      {(total) => {
        const shown = {
          label: browse.label,
          total,
          memoryKey: entry && `${entry} ${view} ${last.order}`,
          busy: last.busy,
          getItem: (index: number) => {
            const comic = last.getItem(index)
            return comic && itemOf(comic, manga)
          },
          onOpen: (index: number) =>
            void navigate({
              to: '/comics/$comicId',
              params: { comicId: String(last.getItem(index)!.id) },
              state: { fromLibrary: true },
            }),
          failed: paged.failed,
          onRangeChange: paged.onRangeChange,
          // The grid of a new order starts anew, and takes over the focus of the old one.
          onLeave: (focused: Element) => {
            const header = focused.getAttribute('data-sort') as Sort | null
            focusRef.current = focused.matches('a') ? 'row' : (header ?? focusRef.current)
          },
          arrive: () => {
            if (focusRef.current !== 'row') return false
            focusRef.current = undefined
            // As a header's button does: not from someone who has since gone elsewhere.
            const at = document.activeElement!
            return at === document.body || at.matches('main h1')
          },
        }
        const key = `${view} ${last.order}`
        if (view !== 'list') return <CoverGrid key={key} {...shown} />
        return (
          <ComicList
            key={key}
            {...shown}
            sorts={sorts}
            measures={measures}
            onSort={onSort}
            focusRef={focusRef}
          />
        )
      }}
    </Results>
  )
}

function SeriesShown({ library, search, entry, onClear }: ShownProps) {
  const navigate = useNavigate()
  const router = useRouter()
  const { q } = search
  const query = address({ library: library.id, q })
  const paged = usePaged<SeriesGroup>(
    ['browse', library.id, 'series', query],
    `/api/series?${query}`,
    (group) => group.series,
  )
  const to = (series: string | null) => ({
    to: '/libraries/$libraryId' as const,
    params: { libraryId: String(library.id) },
    search: { ...search, series: series ?? '' },
  })
  const itemOfGroup = (group: SeriesGroup): CoverItem => ({
    href: router.buildLocation(to(group.series)).href,
    title: group.series ?? browse.noSeries,
    detail: strings.library.comics(group.count),
    status: group.unread ? browse.unread(group.unread) : undefined,
    cover: cover(group.cover_comic_id, group.cover_fingerprint),
  })

  return (
    <Results
      asked={address({ q })}
      total={paged.total}
      error={paged.error}
      onRetry={paged.retry}
      count={browse.seriesCount}
      filtered={!!q}
      onClear={onClear}
    >
      {(total) => (
        <CoverGrid
          key={query}
          label={browse.seriesLabel}
          total={total}
          memoryKey={entry && `${entry} series ${query}`}
          getItem={(index) => {
            const group = paged.getItem(index)
            return group && itemOfGroup(group)
          }}
          onOpen={(index) => void navigate(to(paged.getItem(index)!.series))}
          failed={paged.failed}
          onRangeChange={paged.onRangeChange}
        />
      )}
    </Results>
  )
}

interface ChoiceProps {
  ref?: Ref<HTMLSelectElement>
  label: string
  value: string
  choices: [value: string, label: string][]
  disabled?: boolean
  onChange: (value: string) => void
}

function Choice({ ref, label, value, choices, disabled, onChange }: ChoiceProps) {
  return (
    <label className="choose">
      <span>{label}</span>
      <select ref={ref} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
        {choices.map(([choice, words]) => (
          <option key={choice} value={choice}>
            {words}
          </option>
        ))}
      </select>
    </label>
  )
}
