/** A comic, a page or two at a time, with the whole window to itself. */
import { useQuery } from '@tanstack/react-query'
import { Link, useParams, useRouter } from '@tanstack/react-router'
import {
  type CSSProperties,
  type MouseEvent,
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react'

import { ApiError, request } from '../api'
import { names } from '../names'
import { comicQuery, librariesQuery, type Library, type Schemas } from '../queries'
import { Keys } from '../reader/Keys'
import { Spread } from '../reader/Spread'
import { resumeAt } from '../reader/resume'
import { openPages } from '../reader/storage'
import {
  buildSpreads,
  everyPage,
  fitPages,
  spreadAt,
  TALL,
} from '../reader/spreads'
import { useChoices, useDirection, ZOOMS } from '../reader/useChoices'
import { useControls } from '../reader/useControls'
import { useFullscreen } from '../reader/useFullscreen'
import { useGestures } from '../reader/useGestures'
import { heldWidth, sameFile, useLoader, usePreload, type Wanted } from '../reader/usePreload'
import { randomName, useProgress } from '../reader/useProgress'
import { type Action, useReaderKeys } from '../reader/useReaderKeys'
import { errorText, strings } from '../strings'

const text = strings.reader
type Comic = Schemas['ComicDetail']
// The spreads fetched ahead of the one on screen, and behind it.
const AHEAD = 2
const BEHIND = 1
// How far a key pans, as a share of the window.
const PAN = 0.1
const PAGE_DOWN = 0.9
/** A window with too little room for every control. styles.css has the same rule. */
export const SMALL = '(max-width: 40rem), (max-height: 32rem)'
// How often a comic whose file was replaced is asked for, until the scan has read the new one.
const RELOAD_MS = 2000

export function Reader() {
  const { comicId } = useParams({ strict: false })
  if (!/^\d{1,15}$/.test(comicId ?? '')) {
    return <Closed id={undefined}>{strings.notFound.title}</Closed>
  }
  return <Loaded key={comicId} id={Number(comicId)} />
}

function Loaded({ id }: { id: number }) {
  // The fingerprint of a file that is no longer there.
  const [gone, setGone] = useState<string>()
  // Asked for afresh each time, so that it opens where the person stopped, wherever that was.
  const comic = useQuery({
    ...comicQuery(id),
    refetchOnMount: 'always',
    refetchInterval: (query) =>
      gone && query.state.data?.fingerprint === gone ? RELOAD_MS : false,
  })
  const libraries = useQuery(librariesQuery)
  const data = comic.data

  if (comic.error instanceof ApiError && comic.error.status === 404) {
    return <Closed id={undefined}>{strings.notFound.title}</Closed>
  }
  if (comic.error && !data) return <Closed id={id}>{errorText(comic.error)}</Closed>
  if (!data || libraries.isPending || (!comic.isFetchedAfterMount && !comic.error)) {
    return <Closed id={id}>{strings.loading}</Closed>
  }
  const readable =
    data.file_status === 'present' && !!data.fingerprint && (data.page_count ?? 0) > 0
  if (!readable) return <Closed id={id}>{text.cannot}</Closed>
  const library = libraries.data?.find((l) => l.id === data.library_id)
  return <Book comic={data} library={library} gone={gone} onGone={setGone} />
}

/** Where there is nothing to read. */
function Closed({ id, children }: { id: number | undefined; children: ReactNode }) {
  return (
    <main className="doorway">
      <p>{children}</p>
      <Close id={id} />
    </main>
  )
}

/** Back to the page the reader was opened from, or else to the comic's. */
function useClose(id: number | undefined) {
  const router = useRouter()
  return (event?: MouseEvent) => {
    if (event && (event.button || event.ctrlKey || event.metaKey || event.shiftKey)) return
    event?.preventDefault()
    if (router.history.location.state.fromComic) router.history.back()
    else if (id === undefined) void router.navigate({ to: '/', replace: true })
    else {
      const to = { to: '/comics/$comicId', params: { comicId: String(id) } } as const
      void router.navigate({ ...to, replace: true })
    }
  }
}

function Close({ id }: { id: number | undefined }) {
  const close = useClose(id)
  if (id === undefined) {
    return (
      <Link to="/" className="button" onClick={close}>
        {text.close}
      </Link>
    )
  }
  return (
    <Link to="/comics/$comicId" params={{ comicId: String(id) }} className="button" onClick={close}>
      {text.close}
    </Link>
  )
}

const measureStage = (stage: HTMLDivElement | null) => ({
  width: stage?.clientWidth || window.innerWidth,
  height: stage?.clientHeight || window.innerHeight,
})

const pinchListener = (changed: () => void) => {
  window.visualViewport?.addEventListener('resize', changed)
  return () => window.visualViewport?.removeEventListener('resize', changed)
}

/** Whether the browser's own pinch has zoomed the page, which is then its to move about. */
const usePinched = () =>
  useSyncExternalStore(pinchListener, () => (window.visualViewport?.scale ?? 1) > 1.01)

const smallListener = (changed: () => void) => {
  const query = window.matchMedia(SMALL)
  query.addEventListener('change', changed)
  return () => query.removeEventListener('change', changed)
}

const useSmall = () =>
  useSyncExternalStore(smallListener, () => window.matchMedia(SMALL).matches)

/** Where the middle of the window is, as shares of what is drawn. None on a side where the
 * page is at its start. */
interface Held {
  x?: number
  y?: number
  /** Where a change of size last put the page, which may be short of where it was. */
  put?: { left: number; top: number }
  /** A page to be found again when pairing changes: how far across it the middle of the window
   * was, and which pages were on screen then. */
  across?: { page: number; x: number; from: string }
}

/** The page under the middle of the window, or nearest it, and how far across it that is. */
function underMiddle(stage: HTMLElement): { page: number; x: number } | undefined {
  const middle = stage.getBoundingClientRect().left + stage.clientWidth / 2
  const slots = [...stage.querySelectorAll<HTMLElement>('[data-page]')].map((slot) => {
    const { left, width } = slot.getBoundingClientRect()
    const away = Math.max(left - middle, middle - left - width, 0)
    return { page: Number(slot.dataset.page), x: (middle - left) / width, width, away }
  })
  return slots.filter((slot) => slot.width > 0).sort((a, b) => a.away - b.away)[0]
}

/** Puts the middle of the window back that far across that page, if it is on screen. */
function find(stage: HTMLElement, held: Held, { page, x }: { page: number; x: number }): boolean {
  const slot = stage.querySelector<HTMLElement>(`[data-page="${page}"]`)
  if (!slot) return false
  const { left, width } = slot.getBoundingClientRect()
  const at = left - stage.getBoundingClientRect().left + stage.scrollLeft + x * width
  held.x = at / stage.scrollWidth
  return true
}

/** Notes where the person has moved the page to. A side with nowhere to move, or where it is as
 * a change of size left it, keeps what it had. */
function keep(stage: HTMLElement, held: Held, rtl: boolean): void {
  const { scrollLeft, scrollTop, scrollWidth, scrollHeight, clientWidth, clientHeight } = stage
  const { put } = held
  if (scrollWidth > clientWidth + 1 && !(put && Math.abs(scrollLeft - put.left) < 1)) {
    const atStart = rtl ? scrollLeft >= scrollWidth - clientWidth - 1 : scrollLeft <= 1
    held.x = atStart ? undefined : (scrollLeft + clientWidth / 2) / scrollWidth
  }
  if (scrollHeight > clientHeight + 1 && !(put && Math.abs(scrollTop - put.top) < 1)) {
    held.y = scrollTop <= 1 ? undefined : (scrollTop + clientHeight / 2) / scrollHeight
  }
}

function restore(stage: HTMLElement, held: Held, rtl: boolean): void {
  const { x, y } = held
  if (x !== undefined) stage.scrollLeft = x * stage.scrollWidth - stage.clientWidth / 2
  else stage.scrollLeft = rtl ? stage.scrollWidth : 0
  stage.scrollTop = y === undefined ? 0 : y * stage.scrollHeight - stage.clientHeight / 2
  held.put = { left: stage.scrollLeft, top: stage.scrollTop }
}

/** The size of what the pages are drawn on. */
function useStageSize(stage: React.RefObject<HTMLDivElement | null>) {
  const [size, setSize] = useState(() => measureStage(stage.current))
  useEffect(() => {
    const observer = new ResizeObserver(() => {
      const next = measureStage(stage.current)
      setSize((now) => (now.width === next.width && now.height === next.height ? now : next))
    })
    observer.observe(stage.current!)
    return () => observer.disconnect()
  }, [stage])
  return size
}

/** How tall an element is, padding and border too. */
function useHeight(element: React.RefObject<HTMLElement | null>) {
  const [height, setHeight] = useState(0)
  useEffect(() => {
    const observed = element.current!
    const measure = () => setHeight(observed.offsetHeight)
    const observer = new ResizeObserver(measure)
    observer.observe(observed, { box: 'border-box' })
    measure()
    return () => observer.disconnect()
  }, [element])
  return height
}

interface BookProps {
  comic: Comic
  library: Library | undefined
  gone: string | undefined
  onGone: (fingerprint: string | undefined) => void
}

const isChanged = (error: unknown) => error instanceof ApiError && error.code === 'file_changed'

function Book({ comic, library, gone, onGone }: BookProps) {
  const count = comic.page_count!
  const value = (name: string) => comic.fields[name]?.value ?? null
  const { title } = names(
    {
      title: value('Title'),
      series: value('Series'),
      volume: value('Volume'),
      number: value('Number'),
      file_name: comic.relative_path.split('/').at(-1)!,
    },
    library?.type === 'manga',
  )
  useEffect(() => {
    document.title = `${title} – ${strings.appName}`
  }, [title])

  const sizes = useQuery({
    queryKey: ['pages', comic.id, comic.fingerprint],
    queryFn: async ({ signal }) => {
      const url = `/api/comics/${comic.id}/pages?v=${comic.fingerprint}`
      const response = sameFile(await request(url, { signal }), url)
      return (await response.json()) as Schemas['PageSize'][]
    },
    staleTime: Infinity,
  })
  const pages = sizes.data && everyPage(count, sizes.data)
  // A file that has changed is loaded again, which asks for its sizes.
  const unsized = sizes.isError && !isChanged(sizes.error)
  const [asked, setAsked] = useState(false)

  const [{ mode, fit, zoom }, choose] = useChoices(library?.type)
  const [direction, setDirection] = useDirection(comic)
  // The page the person is at. The spread on screen is the one that holds it.
  const router = useRouter()
  const [entry] = useState(() => router.history.location.state.__TSR_key ?? '')
  const { saver, failed, why } = useProgress(comic)
  const [opened] = useState(() => {
    const { progress } = comic
    saver.see(progress?.last_read_at ?? null)
    // A place still waiting to be saved; or where this entry of the history was, unless the
    // server has heard something newer since; or else where the server says.
    const waiting = saver.pending?.fingerprint === comic.fingerprint ? saver.pending : undefined
    const kept = openPages.get(entry)
    const here =
      kept &&
      (kept.seen === (progress?.last_read_at ?? null) || kept.saved === progress?.page)
    const page = waiting?.page ?? (here ? kept.page : resumeAt(progress, count))
    // A reload is the same reading; anything else that opens the reader is another.
    const same = here && kept.reading ? kept : undefined
    return {
      page: Math.max(0, Math.min(page, count - 1)),
      session: same?.reading ?? randomName(),
      ended: !!same?.ended,
    }
  })
  const [session, setSession] = useState(opened.session)
  // The last reading that has seen the last page.
  const [endedIn, setEndedIn] = useState(opened.ended ? opened.session : undefined)
  const [anchor, setAnchor] = useState(opened.page)
  // How many turns the person has made: opening a comic saves nothing.
  const [turns, setTurns] = useState(0)
  const [atEnd, setAtEnd] = useState(false)
  // The file can be replaced while it is being read. The person stays on the same page where
  // there is one, and it is saved in the new file only if it is well short of its end: a turn
  // made in the old file must not finish the new one.
  const [file, setFile] = useState({ fingerprint: comic.fingerprint, count })
  const [notice, setNotice] = useState<string>()
  if (file.fingerprint !== comic.fingerprint) {
    setFile({ fingerprint: comic.fingerprint, count })
    setNotice(file.count === count ? undefined : text.replaced(count))
    if (anchor >= count - 2) setTurns(0)
    setAtEnd(false)
  }
  // Without their sizes, pages can't be paired: show the one, rather than wait.
  const spreads = buildSpreads(
    pages ?? Array.from({ length: count }, () => TALL),
    pages ? mode : 'single',
    direction,
  )
  const at = spreadAt(spreads, anchor)
  const spread = spreads[at]!

  // Larger text or a notch makes it taller, and the bottom bar must stop short of it.
  const topBar = useRef<HTMLDivElement>(null)
  const topHeight = useHeight(topBar)
  const stage = useRef<HTMLDivElement>(null)
  const stageSize = useStageSize(stage)
  const drawn = (indexes: number[]) =>
    fitPages(
      indexes.map((index) => pages?.[index] ?? TALL),
      fit,
      zoom,
      stageSize,
    )
  const loader = useLoader()
  const wanted = (indexes: number[] = []): Wanted[] => {
    const size = drawn(indexes)
    return indexes.map((index, n) => {
      const url = (width: number) =>
        `/api/comics/${comic.id}/pages/${index}?width=${width}&v=${comic.fingerprint}`
      return { index, url: url(heldWidth(loader, url, size[n]!.width)) }
    })
  }
  const nearby = [
    ...Array.from({ length: AHEAD }, (_, n) => spreads[at + n + 1]),
    ...Array.from({ length: BEHIND }, (_, n) => spreads[at - n - 1]),
  ]
  const { shown, ready } = usePreload(
    loader,
    wanted(spread),
    nearby.flatMap((indexes) => wanted(indexes).map((page) => page.url)),
  )
  const changed =
    isChanged(sizes.error) ||
    [spread, ...nearby].some((indexes) =>
      wanted(indexes).some(({ url }) => {
        const page = loader.get(url)
        return page?.state === 'failed' && isChanged(page.error)
      }),
    )
  useEffect(() => {
    if (changed) onGone(comic.fingerprint!)
    else if (ready) onGone(undefined)
  }, [changed, ready, comic.fingerprint, onGone])
  const shownSizes = drawn(shown.map((page) => page.index))
  // Whether what is on screen is larger than the window, and so is moved about in it.
  const wider = shownSizes.reduce((sum, size) => sum + size.width, 0) > stageSize.width + 1
  const taller = (shownSizes[0]?.height ?? 0) > stageSize.height + 1
  const pinched = usePinched()

  // A new page starts at its top, on the side it is read from. A change of fit, zoom, window
  // or pairing keeps what was being read in sight.
  const first = shown[0]?.index
  const onScreen = shown.map((page) => page.index).join()
  const drawnWidth = shownSizes.reduce((sum, size) => sum + size.width, 0)
  const drawnHeight = shownSizes[0]?.height ?? 0
  const held = useRef<Held>({})
  const was = useRef({ first, direction })
  useLayoutEffect(() => {
    const element = stage.current!
    const rtl = direction === 'rtl'
    const before = was.current
    was.current = { first, direction }
    const turned = first !== before.first || direction !== before.direction
    const { across } = held.current
    if (across && across.from !== onScreen) {
      held.current.across = undefined
      if (find(element, held.current, across)) return restore(element, held.current, rtl)
    }
    if (!turned) return restore(element, held.current, rtl)
    held.current = {}
    element.scrollTo(rtl ? element.scrollWidth : 0, 0)
  }, [onScreen, first, direction, drawnWidth, drawnHeight])

  useEffect(() => stage.current!.focus({ preventScroll: true }), [])

  // What is saved is the first page of the spread in reading order, or the comic's last page
  // once that is on screen.
  const leftAt = Math.min(...spread)
  const last = spread.includes(count - 1)
  const saved = last ? count - 1 : leftAt
  const ended = endedIn === session
  if (turns && (last || atEnd) && !ended) setEndedIn(session)
  useEffect(() => {
    if (!turns) return
    openPages.set(entry, { page: leftAt, saved, seen: saver.heard, reading: session, ended })
  }, [turns, leftAt, saved, entry, saver, session, ended])
  // Coming back to this place in the history, after closing, is another reading.
  useEffect(
    () => () => {
      const kept = openPages.get(entry)
      if (kept) openPages.set(entry, { ...kept, reading: undefined })
    },
    [entry],
  )
  // A turn is recorded at once and confirmed by its pictures. Where they say the file has
  // been replaced, the server is asked about it before anything is sent.
  const done = useRef('')
  const fingerprint = comic.fingerprint!
  useEffect(() => {
    const what = `${fingerprint} ${turns} ${saved} ${last || atEnd}`
    if (!turns || done.current === what) return
    done.current = what
    saver.save(saved, last || atEnd, fingerprint, session)
  }, [turns, saved, last, atEnd, fingerprint, saver, session])
  useEffect(() => {
    if (changed) saver.doubt()
    else if (ready) saver.confirm()
  }, [changed, ready, turns, saved, last, atEnd, saver])

  const go = (to: number) => {
    const next = spreads[to]
    if (!next || to === at) return
    // Turning on from the first page, having seen the end, is reading it again.
    if (ended && at === 0 && to === 1) setSession(randomName())
    setAnchor(Math.min(...next))
    setAtEnd(false)
    setTurns((n) => n + 1)
    setNotice(undefined)
    // What failed while fetched ahead is tried again now that it matters.
    loader.retryFailed()
  }
  const turn = (by: number) => {
    if (at + by < spreads.length) return go(at + by)
    // Going on past the last page says it has been read, even where it was opened there.
    setAtEnd(true)
    setTurns((n) => n + 1)
  }
  const rtl = direction === 'rtl'
  const towards = (side: 'left' | 'right') => turn((side === 'right') !== rtl ? 1 : -1)

  const pan = (across: number, down: number) =>
    stage.current!.scrollBy({
      left: Math.round(across * stageSize.width),
      top: Math.round(down * stageSize.height),
    })
  // Down the page first, then on to the next.
  const readOn = (by: 1 | -1) => {
    const { scrollTop, clientHeight, scrollHeight } = stage.current!
    const more = by > 0 ? scrollTop + clientHeight < scrollHeight - 2 : scrollTop > 2
    if (more) pan(0, by * PAGE_DOWN)
    else turn(by)
  }

  const close = useClose(comic.id)
  const screens = useFullscreen()
  const controls = useControls()
  const { show } = controls
  const [keysListed, setKeysListed] = useState(false)
  // Said at the end of the comic, where there is no page to change.
  useEffect(() => {
    if (atEnd) show()
  }, [atEnd, show])
  useReaderKeys((action: Action) => {
    if (action === 'left' || action === 'right') {
      if (wider) pan(action === 'left' ? -PAN : PAN, 0)
      else towards(action)
    } else if (action === 'up' || action === 'down') {
      if (!taller) return false
      pan(0, action === 'up' ? -PAN : PAN)
    } else if (action === 'forward') readOn(1)
    else if (action === 'back') readOn(-1)
    else if (action === 'first') go(0)
    else if (action === 'last') go(spreads.length - 1)
    else if (action === 'fullscreen') {
      if (!screens.supported) return false
      screens.toggle()
    } else if (action === 'escape') {
      if (!screens.escape()) close()
    } else return false
    return true
  })
  const gestures = useGestures({
    swipes: !wider && !pinched,
    onDrag: (dx, dy) => {
      if (wider || taller) stage.current!.scrollBy(0 - dx, 0 - dy)
    },
    // A finger drawn leftwards brings in what is on the right.
    onSwipe: (side) => towards(side === 'left' ? 'right' : 'left'),
    onTap: (place) => {
      if (place === 'middle') controls.toggle()
      else towards(place)
    },
  })

  // Zoomed past the window's width, the page being read is the one in the middle of it, which
  // pairing or unpairing must not lose.
  const pair = () => {
    const page = wider ? underMiddle(stage.current!) : undefined
    if (page) {
      held.current.across = { ...page, from: onScreen }
      setAnchor(page.page)
    }
    choose({ mode: mode === 'double' ? 'single' : 'double' })
  }

  const reading = [...spread].sort((a, b) => a - b)
  const buttons = [
    { ...text.first, to: 0, extra: true },
    { ...text.previous, to: at - 1, extra: false },
    { ...text.next, to: at + 1, extra: false },
    { ...text.last, to: spreads.length - 1, extra: true },
  ]
  if (rtl) buttons.reverse()
  // On a small window all but the place, Previous, Next and View are put away.
  const [open, setOpen] = useState(false)
  // The button that closes it is shown only in a small window.
  const small = useSmall()
  if (open && !small) setOpen(false)
  // From fit width or height, a step goes on from the zoom last used.
  const zoomButton = (label: string, sign: string, to: number | undefined) => (
    <button
      type="button"
      aria-label={label}
      aria-disabled={to === undefined}
      onClick={() => to !== undefined && choose({ fit: 'zoom', zoom: to })}
    >
      {sign}
    </button>
  )

  // A click leaves the focus on the page, so that the controls can go and the keys still work.
  const bar = {
    onMouseDown: (event: MouseEvent) => event.preventDefault(),
    onFocus: show,
    'data-away': controls.shown ? undefined : true,
  }

  return (
    <main
      className="reader"
      onPointerMove={(event) => {
        if (event.pointerType === 'mouse') show()
      }}
    >
      <div
        ref={stage}
        className="stage"
        role="region"
        aria-label={text.pagesOf(title)}
        tabIndex={0}
        // What a finger does here: see styles.css.
        data-touch={pinched ? 'browser' : wider ? 'pan' : 'turn'}
        data-grab={wider || taller || undefined}
        onScroll={(event) => keep(event.currentTarget, held.current, direction === 'rtl')}
        {...gestures}
      >
        {shown.length === 0 && <p className="loading">{strings.loading}</p>}
        <Spread
          pages={shown.map((page, n) => ({
            ...page,
            size: shownSizes[n]!,
            page: loader.get(page.url),
          }))}
          onRetry={(url) => loader.retry(url)}
        />
      </div>
      {!ready && shown.length > 0 && <p className="turning">{strings.loading}</p>}
      <div className="notices" role="status">
        {gone === fingerprint && <p>{text.changing}</p>}
        {notice && <p>{notice}</p>}
        {unsized && (mode === 'double' || asked) && (
          <p>
            {text.unsized}{' '}
            <button
              type="button"
              onClick={() => {
                stage.current!.focus({ preventScroll: true })
                void sizes.refetch()
              }}
            >
              {strings.tryAgain}
            </button>
          </p>
        )}
        {failed && <p className="unsaved">{why ? `${text.unsaved} ${why}` : text.unsaved}</p>}
      </div>
      <div ref={topBar} className="reader-bar top" {...bar}>
        <Close id={comic.id} />
        <h1>
          <bdi>{title}</bdi>
        </h1>
        {screens.supported && (
          <button type="button" aria-pressed={screens.on} onClick={screens.toggle}>
            {text.fullScreen}
          </button>
        )}
        <button type="button" onClick={() => setKeysListed(true)}>
          {text.keys.open}
        </button>
      </div>
      <div
        className="reader-bar bottom"
        style={topHeight ? ({ '--top-bar': `${topHeight}px` } as CSSProperties) : undefined}
        data-open={open || undefined}
        {...bar}
      >
        <p data-testid="where" role="status">
          {reading.length > 1
            ? text.whereTwo(reading[0]! + 1, reading[1]! + 1, count)
            : text.where(reading[0]! + 1, count)}
          {atEnd && `. ${text.end}`}
        </p>
        <div className="turns" role="group" aria-label={text.turns}>
          {buttons.map(({ short, full, to, extra }) => (
            <button
              key={full}
              type="button"
              className={extra ? 'extra' : undefined}
              aria-label={full}
              // Next stays usable at the end, where it finishes the comic.
              aria-disabled={to === at || to < 0 || (to >= spreads.length && atEnd)}
              onClick={() => (to >= spreads.length ? turn(1) : go(to))}
            >
              {short}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="view-toggle"
          aria-expanded={open}
          aria-controls="reader-more"
          onClick={() => setOpen(!open)}
        >
          {text.view}
        </button>
        <div id="reader-more" className="more">
          <div className="shown-how" role="group" aria-label={text.options}>
          <button
            type="button"
            aria-pressed={mode === 'double'}
            aria-disabled={unsized || undefined}
            // Where pages can't be paired, asking for two says why.
            onClick={() => (unsized ? setAsked(true) : pair())}
          >
            {text.two}
          </button>
          <button
            type="button"
            aria-pressed={rtl}
            onClick={() => setDirection(rtl ? 'ltr' : 'rtl')}
          >
            {text.rightToLeft}
          </button>
          </div>
          <div className="shown-how" role="group" aria-label={text.size}>
            <button
              type="button"
              aria-pressed={fit === 'zoom' && zoom === 100}
              onClick={() => choose({ fit: 'zoom', zoom: 100 })}
            >
              {text.fitPage}
            </button>
            {(['width', 'height'] as const).map((to) => (
              <button
                key={to}
                type="button"
                aria-pressed={fit === to}
                onClick={() => choose({ fit: to })}
              >
                {to === 'width' ? text.fitWidth : text.fitHeight}
              </button>
            ))}
            <span className="zoom">
              {zoomButton(text.zoomOut, '−', ZOOMS.findLast((step) => step < zoom))}
              <span data-testid="zoom">{`${zoom}%`}</span>
              {zoomButton(text.zoomIn, '+', ZOOMS.find((step) => step > zoom))}
            </span>
          </div>
        </div>
      </div>
      {keysListed && (
        <Keys fullscreen={screens.supported} onClose={() => setKeysListed(false)} />
      )}
    </main>
  )
}
