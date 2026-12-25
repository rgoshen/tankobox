import { useQuery } from '@tanstack/react-query'
import {
  Link,
  useLocation,
  useNavigate,
  useParams,
  useRouter,
  useSearch,
} from '@tanstack/react-router'
import { useCallback, useRef } from 'react'

import {
  type BrowseSearch,
  type ComicItem,
  defaultOrder,
  type Order,
  type Sort,
  SORTS,
  TIME_SORTS,
  type SeriesGroup,
  type Status,
  STATUSES,
  usePaged,
  useScanRefresh,
  type View,
} from '../browsing'
import { ComicList, type ListItem } from '../components/ComicList'
import { CoverGrid, type CoverItem } from '../components/CoverGrid'
import { LibraryCard } from '../components/LibraryCard'
import { Heading, Loading, NothingHere } from '../components/Page'
import { Results } from '../components/Results'
import { SearchBox } from '../components/SearchBox'
import { names } from '../names'
import { scansQuery, librariesQuery, type Library } from '../queries'
import { errorText, strings } from '../strings'

const text = strings.libraries
const browse = strings.browse

export function Libraries() {
  const libraries = useQuery(librariesQuery)
  const scans = useQuery(scansQuery)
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

interface ComicsProps extends ShownProps {
  /** Sorts by this, or turns the order round if it is the sort already. */
  onSort: (sort: Sort) => void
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

  const { q, status, series, view = 'covers', sort = 'series' } = search
  const order = search.order ?? defaultOrder(sort)
  const orders = TIME_SORTS.includes(sort) ? browse.times : browse.names
  const groups = view === 'series' && series === undefined
  const onSort = (next: Sort) => {
    if (next !== sort) {
      change({ sort: next === 'series' ? undefined : next, order: undefined })
      return
    }
    const turned = order === 'asc' ? 'desc' : 'asc'
    change({ order: turned === defaultOrder(sort) ? undefined : turned })
  }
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
    <div className="browse">
      {series !== undefined && (
        <p>
          <Link
            className="tap"
            to="/libraries/$libraryId"
            params={{ libraryId: String(library.id) }}
            search={{ q, view: 'series' }}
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
        {!groups && (
          <>
            <Choice
              label={browse.sort}
              value={sort}
              choices={SORTS.map((value) => [value, browse.sorts[value]])}
              onChange={(value) =>
                change({ sort: value === 'series' ? undefined : (value as Sort), order: undefined })
              }
            />
            <Choice
              label={browse.order}
              value={order}
              choices={(['asc', 'desc'] as const).map((value) => [value, orders[value]])}
              onChange={(value) =>
                change({ order: value === defaultOrder(sort) ? undefined : (value as Order) })
              }
            />
            <Choice
              label={browse.status}
              value={status ?? ''}
              choices={[
                ['', browse.all],
                ...STATUSES.map((value): [string, string] => [value, browse.statuses[value]]),
              ]}
              onChange={(value) => change({ status: (value || undefined) as Status | undefined })}
            />
          </>
        )}
      </div>

      {groups ? <SeriesShown {...shown} /> : <ComicsShown {...shown} onSort={onSort} />}
    </div>
  )
}

function ComicsShown({ library, search, entry, onClear, onSort }: ComicsProps) {
  const navigate = useNavigate()
  const pressedRef = useRef<Sort>(undefined)
  const { q, status, series, view, sort = 'series', order } = search
  const query = address({ library: library.id, q, series, status, sort, order })
  const paged = usePaged<ComicItem>(
    ['browse', library.id, 'comics', query],
    `/api/comics?${query}`,
    (comic) => comic.id,
  )
  const manga = library.type === 'manga'

  return (
    <Results
      asked={address({ q, status, series })}
      total={paged.total}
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
          memoryKey: entry && `${entry} ${view} ${query}`,
          getItem: (index: number) => {
            const comic = paged.getItem(index)
            return comic && itemOf(comic, manga)
          },
          onOpen: (index: number) =>
            void navigate({
              to: '/comics/$comicId',
              params: { comicId: String(paged.getItem(index)!.id) },
              state: { fromLibrary: true },
            }),
          failed: paged.failed,
          onRangeChange: paged.onRangeChange,
        }
        const key = `${view} ${query}`
        if (view !== 'list') return <CoverGrid key={key} {...shown} />
        return (
          <ComicList
            key={key}
            {...shown}
            sort={sort}
            order={order ?? defaultOrder(sort)}
            onSort={onSort}
            pressedRef={pressedRef}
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
  label: string
  value: string
  choices: [value: string, label: string][]
  onChange: (value: string) => void
}

function Choice({ label, value, choices, onChange }: ChoiceProps) {
  return (
    <label className="choose">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {choices.map(([choice, words]) => (
          <option key={choice} value={choice}>
            {words}
          </option>
        ))}
      </select>
    </label>
  )
}
