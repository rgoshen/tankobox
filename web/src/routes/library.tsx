import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useNavigate, useParams, useSearch } from '@tanstack/react-router'
import { useCallback, useRef, useState } from 'react'

import {
  type BrowseSearch,
  type ComicItem,
  defaultOrder,
  type Order,
  type Sort,
  SORTS,
  type Status,
  STATUSES,
  usePaged,
  useScanRefresh,
} from '../browsing'
import { CoverGrid, type CoverItem } from '../components/CoverGrid'
import { LibraryCard } from '../components/LibraryCard'
import { LoadError } from '../components/LoadError'
import { Heading, Loading, NothingHere } from '../components/Page'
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

function itemOf(comic: ComicItem, manga: boolean): CoverItem {
  const { title, detail } = names(comic, manga)
  const problem =
    comic.file_status === 'missing'
      ? browse.missing
      : comic.file_status === 'unreadable'
        ? browse.unreadable
        : undefined
  const { progress } = comic
  const read = progress?.finished
    ? browse.read
    : progress?.page
      ? browse.onPage(progress.page + 1, comic.page_count)
      : undefined
  return {
    href: `/comics/${comic.id}`,
    title,
    detail,
    status: problem ?? read,
    problem: !!problem,
    // A missing comic's file is gone: a cover is stored already, or never will be.
    retry: comic.file_status !== 'missing',
    cover: comic.fingerprint && `/api/comics/${comic.id}/cover?v=${comic.fingerprint}`,
  }
}

const address = (values: Record<string, string | number | undefined>) =>
  new URLSearchParams(
    Object.entries(values).flatMap(([name, value]) =>
      value === undefined ? [] : [[name, String(value)]],
    ),
  ).toString()

function Browse({ library }: { library: Library }) {
  const search: BrowseSearch = useSearch({ strict: false })
  const navigate = useNavigate()
  const searchBox = useRef<HTMLInputElement>(null)
  // Names the history entry, for the grid to remember its place by. None once it is left.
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

  const { q, status, sort = 'series' } = search
  const order = search.order ?? defaultOrder(sort)
  const query = address({ library: library.id, q, status, sort, order: search.order })
  const paged = usePaged<ComicItem>(
    ['browse', library.id, 'comics', query],
    `/api/comics?${query}`,
    (comic) => comic.id,
  )
  const { total } = paged

  // Said once the results of a new search are in, and not when a scan adds to them.
  const asked = address({ q, status })
  const [said, setSaid] = useState({ asked, text: '' })
  if (total !== undefined && said.asked !== asked) {
    setSaid({ asked, text: strings.library.comics(total) })
  }

  const manga = library.type === 'manga'
  const orders = sort === 'added' || sort === 'last_read' ? browse.times : browse.names

  return (
    <div className="browse">
      <Heading>{library.name}</Heading>
      {library.status === 'offline' && <p className="obi padded">{strings.library.offline}</p>}

      <div className="controls">
        <SearchBox ref={searchBox} value={q ?? ''} onSearch={onSearch} />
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
      </div>

      <p role="status" className="visually-hidden" data-testid="results">
        {said.asked === asked ? said.text : ''}
      </p>
      {total === undefined && !paged.error && <Loading />}
      {total === 0 && !q && !status && <p>{browse.none}</p>}
      {total === 0 && (q || status) && (
        <>
          <p>{browse.noMatch}</p>
          <button
            type="button"
            onClick={() => {
              change({ q: undefined, status: undefined })
              // The button goes with the message.
              searchBox.current?.focus()
            }}
          >
            {browse.clear}
          </button>
        </>
      )}
      {!!total && (
        <>
          <p className="hint">{strings.library.comics(total)}</p>
          <CoverGrid
            key={query}
            label={browse.label}
            total={total}
            memoryKey={entry && `${entry} ${query}`}
            getItem={(index) => {
              const comic = paged.getItem(index)
              return comic && itemOf(comic, manga)
            }}
            onOpen={(index) =>
              void navigate({
                to: '/comics/$comicId',
                params: { comicId: String(paged.getItem(index)!.id) },
                state: { fromLibrary: true },
              })
            }
            failed={paged.failed}
            onRangeChange={paged.onRangeChange}
          />
        </>
      )}
      {/* Last, so that it can stay at the foot of the window. */}
      {paged.error && <LoadError error={paged.error} onRetry={paged.retry} />}
    </div>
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
