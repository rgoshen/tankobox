/** Everything Tankobox knows about one comic. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useRouter } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import { api, ApiError } from '../api'
import { Cover } from '../components/Cover'
import { Dialog } from '../components/Dialog'
import { Heading, Loading, NothingHere } from '../components/Page'
import { names } from '../names'
import { comicQuery, librariesQuery, type Library, type Schemas } from '../queries'
import { resumeAt, statusOf } from '../reader/resume'
import { saverFor, useUnsaved } from '../reader/useProgress'
import { errorText, strings } from '../strings'

const text = strings.comic
type Comic = Schemas['ComicDetail']

// These are shown elsewhere on the page, or say what another part of it says better.
const NOT_LISTED = new Set(['Title', 'Manga', 'PageCount', 'Year', 'Month', 'Day'])

export function Comic() {
  const { comicId } = useParams({ strict: false })
  // Anything else names no comic, and is not sent to the server.
  if (!/^\d{1,15}$/.test(comicId ?? '')) return <NothingHere />
  return <Loaded key={comicId} id={Number(comicId)} />
}

function Loaded({ id }: { id: number }) {
  const comic = useQuery(comicQuery(id))
  const libraries = useQuery(librariesQuery)

  if (comic.error instanceof ApiError && comic.error.status === 404) return <NothingHere />
  if (comic.error && !comic.data) {
    return (
      <p className="error" role="alert">
        {errorText(comic.error)}
      </p>
    )
  }
  if (!comic.data || libraries.isPending) return <Loading />
  // Without its library the page can't know a chapter from an issue, so it says so.
  if (libraries.error && !libraries.data) {
    return <NoLibraries error={libraries.error} onRetry={() => void libraries.refetch()} />
  }
  const library = libraries.data?.find((l) => l.id === comic.data.library_id)
  return <Page comic={comic.data} library={library} />
}

function NoLibraries({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const retry = useRef<HTMLButtonElement>(null)
  // Trying again takes the button away. It takes the focus each time it comes back.
  useEffect(() => retry.current?.focus(), [])
  return (
    <>
      <p className="error" role="alert">
        {errorText(error)}
      </p>
      <button ref={retry} type="button" onClick={onRetry}>
        {strings.tryAgain}
      </button>
    </>
  )
}

/** To the comic's library: back to where the person was, if they came from there. */
function Back({ library }: { library: Library }) {
  const router = useRouter()
  return (
    <p>
      <Link
        className="tap"
        to="/libraries/$libraryId"
        params={{ libraryId: String(library.id) }}
        onClick={(event) => {
          if (event.button || event.ctrlKey || event.metaKey || event.shiftKey) return
          if (!router.history.location.state.fromLibrary) return
          event.preventDefault()
          router.history.back()
        }}
      >
        {text.back(library.name)}
      </Link>
    </p>
  )
}

const pad = (value: string) => value.padStart(2, '0')

function published({ Year, Month, Day }: Partial<Comic['fields']>): string | undefined {
  if (!Year) return
  let date = Year.value
  if (Month) date += `-${pad(Month.value)}`
  if (Month && Day) date += `-${pad(Day.value)}`
  return date
}

function details(comic: Comic, manga: boolean): [string, string][] {
  const order = Object.keys(text.fields)
  const rank = (name: string) => (order.includes(name) ? order.indexOf(name) : order.length)
  const rows: [string, string][] = Object.entries(comic.fields)
    .filter(([name]) => !NOT_LISTED.has(name))
    .map(([name, field]) => [name, field.value])
  const date = published(comic.fields)
  if (date) rows.push(['Published', date])
  return rows
    .sort(([a], [b]) => rank(a) - rank(b))
    .map(([name, value]) => [
      name === 'Number' && manga ? text.chapter : (text.fields[name] ?? name),
      value,
    ])
}

const bytes = (size: number) => {
  // Intl has no short plural for bytes.
  if (size < 1024) return text.bytes(size)
  const units = ['byte', 'kilobyte', 'megabyte', 'gigabyte'] as const
  const at = Math.min(units.length - 1, Math.floor(Math.log2(Math.max(size, 1)) / 10))
  return new Intl.NumberFormat('en', {
    style: 'unit',
    unit: units[at],
    maximumFractionDigits: 1,
  }).format(size / 1024 ** at)
}

const day = (when: string) =>
  new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(when))

function fileFacts(comic: Comic): [string, string][] {
  const facts: [string, string][] = [
    [text.path, comic.relative_path],
    [text.size, bytes(comic.size)],
    [text.pages, comic.page_count === null ? text.unknown : String(comic.page_count)],
    [text.format, text.formats[comic.format]],
    [text.direction, comic.reading_direction === 'rtl' ? text.rightToLeft : text.leftToRight],
    [text.added, day(comic.added_at)],
  ]
  if (comic.modified_at) facts.push([text.modified, day(comic.modified_at)])
  return facts
}

// The newest reads that are shown without asking.
const SHOWN = 5

function Dates({ reads }: { reads: string[] }) {
  return (
    <ul className="reads">
      {reads.map((when, index) => (
        <li key={index}>
          <time dateTime={when}>{day(when)}</time>
        </li>
      ))}
    </ul>
  )
}

/** When the comic was finished, newest first. */
function History({ reads }: { reads: string[] }) {
  if (!reads.length) return null
  const older = reads.slice(SHOWN)
  return (
    <section aria-labelledby="history">
      <h2 id="history">{text.history}</h2>
      <p>{text.readTimes(reads.length)}</p>
      <Dates reads={reads.slice(0, SHOWN)} />
      {older.length > 0 && (
        <details>
          <summary className="tap">{text.earlier(older.length)}</summary>
          <Dates reads={older} />
        </details>
      )}
    </section>
  )
}

function Facts({ title, facts }: { title: string; facts: [string, string][] }) {
  if (!facts.length) return null
  return (
    <>
      <h2>{title}</h2>
      <dl className="facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <bdi>{value}</bdi>
            </dd>
          </div>
        ))}
      </dl>
    </>
  )
}

function Page({ comic, library }: { comic: Comic; library: Library | undefined }) {
  const manga = library?.type === 'manga'
  const value = (name: string) => comic.fields[name]?.value ?? null
  const { title } = names(
    {
      title: value('Title'),
      series: value('Series'),
      volume: null,
      number: value('Number'),
      file_name: comic.relative_path.split('/').at(-1)!,
    },
    manga,
  )
  const cover = comic.fingerprint && `/api/comics/${comic.id}/cover?v=${comic.fingerprint}`

  return (
    <>
      {library && <Back library={library} />}
      <Heading>{title}</Heading>
      {comic.file_status === 'missing' && <p className="obi padded">{text.missing}</p>}
      {comic.file_status === 'unreadable' && (
        <p className="obi padded">{text.unreadable(comic.status_reason)}</p>
      )}
      <div className="comic">
        {/* A missing comic's file is gone: a cover is stored already, or never will be. */}
        <Cover
          key={`${cover} ${comic.file_status}`}
          src={cover}
          title={title}
          retry={comic.file_status !== 'missing'}
        />
        <div>
          <Actions comic={comic} title={title} />
          <History reads={comic.reads} />
          <Facts title={text.details} facts={details(comic, manga)} />
          <Facts title={text.file} facts={fileFacts(comic)} />
        </div>
      </div>
    </>
  )
}

function Actions({ comic, title }: { comic: Comic; title: string }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const router = useRouter()
  const [removing, setRemoving] = useState(false)
  const url = `/api/comics/${comic.id}`
  // A place the reader could not save yet is where the person is, whatever the server says.
  const waiting = useUnsaved(comic)
  const before = !!comic.progress?.finished
  // Within the reading that finished it, a comic stays read.
  const done = !!waiting && (waiting.finished || (waiting.ended && before))
  const progress = waiting
    ? {
        page: waiting.page,
        finished: done,
        status: statusOf(waiting.page, done, before),
        last_read_at: comic.progress?.last_read_at ?? '',
        status_changed_at: comic.progress?.status_changed_at ?? null,
      }
    : comic.progress
  const status = progress?.status ?? 'unread'
  const finished = status === 'read'
  const started = status !== 'unread'
  const resume = resumeAt(progress, comic.page_count ?? 0)
  const mark = useMutation({
    // A mark takes the place of any save of the reader's that is waiting or on its way, but
    // only once it has been made.
    mutationFn: async (finished: boolean) => {
      const held = saverFor(comic, queryClient).hold(finished)
      try {
        const stored = await api<Schemas['Progress']>(`${url}/progress`, {
          method: 'PUT',
          json: {
            page: finished ? Math.max((comic.page_count ?? 1) - 1, 0) : 0,
            finished,
            ...held.stead,
          },
        })
        held.done()
        return stored
      } catch (error) {
        held.failed()
        throw error
      }
    },
    onSuccess: (stored) => {
      const { queryKey } = comicQuery(comic.id)
      // Into what is cached now, which may have been read again since this page was drawn.
      queryClient.setQueryData(queryKey, (held) => held && { ...held, progress: stored })
      // For the history.
      void queryClient.invalidateQueries({ queryKey })
      void queryClient.invalidateQueries({ queryKey: ['browse', comic.library_id] })
    },
  })
  const remove = useMutation({
    mutationFn: () => api(url, { method: 'DELETE' }),
    onSuccess: async () => {
      void queryClient.invalidateQueries({ queryKey: librariesQuery.queryKey })
      void queryClient.invalidateQueries({ queryKey: ['browse', comic.library_id] })
      // No step back leads to the comic that is gone. Going back keeps the grid where it was,
      // though Forward then finds no comic: a page can drop that step only by adding one.
      if (router.history.location.state.fromLibrary) router.history.back()
      else {
        await navigate({
          to: '/libraries/$libraryId',
          params: { libraryId: String(comic.library_id) },
          replace: true,
        })
      }
      queryClient.removeQueries({ queryKey: comicQuery(comic.id).queryKey })
    },
  })
  const ask = (finish: boolean, possible: boolean) => {
    if (possible && !mark.isPending) mark.mutate(finish)
  }

  return (
    <>
      <p role="status" data-testid="progress">
        {finished
          ? text.read
          : started
            ? text.onPage((progress?.page ?? 0) + 1, comic.page_count)
            : text.notRead}
      </p>
      {waiting && (
        <p className="error" role="status">
          {text.unsaved(waiting.page + 1)}
        </p>
      )}
      {/* The two that mark stay whatever they would do, so that focus is not lost. */}
      <div className="actions">
        {comic.file_status === 'present' && !!comic.fingerprint && !!comic.page_count && (
          <Link
            className="button primary"
            to="/comics/$comicId/read"
            params={{ comicId: String(comic.id) }}
            state={{ fromComic: true }}
          >
            {resume || status === 'in_progress'
              ? text.continueReading(resume + 1)
              : finished
                ? text.readAgain
                : text.startReading}
          </Link>
        )}
        <button type="button" aria-disabled={finished} onClick={() => ask(true, !finished)}>
          {text.markRead}
        </button>
        <button type="button" aria-disabled={!started} onClick={() => ask(false, started)}>
          {text.markUnread}
        </button>
        {comic.file_status === 'missing' && (
          <button type="button" onClick={() => setRemoving(true)}>
            {text.remove}
          </button>
        )}
      </div>
      {mark.isError && (
        <p className="error" role="alert">
          {errorText(mark.error)}
        </p>
      )}
      {removing && (
        <Dialog title={text.removeTitle(title)} onClose={() => setRemoving(false)}>
          {(close) => (
            <>
              <p>{text.removeWarning}</p>
              {remove.isError && (
                <p className="error" role="alert">
                  {errorText(remove.error)}
                </p>
              )}
              <div className="actions">
                <button type="button" onClick={close}>
                  {text.keep}
                </button>
                <button
                  type="button"
                  className="danger"
                  aria-disabled={remove.isPending}
                  onClick={() => {
                    if (!remove.isPending) remove.mutate()
                  }}
                >
                  {text.removeConfirm}
                </button>
              </div>
            </>
          )}
        </Dialog>
      )}
    </>
  )
}
