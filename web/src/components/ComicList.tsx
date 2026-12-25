/** Comics as a table, one a row, with headers that say and change the order. On a narrow screen
 * a row has the comic's two lines, and under them only what says how far it is read, and what it
 * is sorted by. */
import {
  Fragment,
  type MouseEvent,
  type RefObject,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'

import type { Sort, SortBy } from '../browsing'
import { strings } from '../strings'
import type { CoverItem } from './CoverGrid'
import { SortMark } from './SortMark'
import { type Layout, type Props, type Table, VirtualGrid } from './VirtualGrid'

const browse = strings.browse

export interface ListItem extends CoverItem {
  /** What the Series column says of it. */
  series?: string
  /** The volume and number that end `title`, `detail` or `series`, never to be cut off. */
  numbering?: string
  pages?: string
  /** What is wrong with it, or else how far it has been read. */
  state: string
  statusChanged: string | null
  lastRead: string | null
  added: string
}

export interface ListProps extends Props<ListItem> {
  /** The sorts the list is in, the main one first. */
  sorts: SortBy[]
  onSort: (sort: Sort) => void
  /** The sort whose header was pressed, for its button to take the focus back once drawn. */
  pressedRef: RefObject<Sort | undefined>
}

type Column = 'series' | 'pages' | 'status' | 'status_changed' | 'last_read' | 'added'
/** The columns after the title's, in order. */
const COLUMNS: Column[] = ['series', 'pages', 'status', 'status_changed', 'last_read', 'added']
type Measured = 'title' | Column
const MEASURED: Measured[] = ['title', ...COLUMNS]
// In rem, what each column has unless its text needs more. The title's and the series' share
// what is left, three parts to two, and these are the least they have.
const WIDTHS: Record<Measured, number> = {
  title: 12,
  series: 8,
  pages: 5,
  status: 8,
  status_changed: 8.25,
  last_read: 8.25,
  added: 8.25,
}
const GAP = 0.75
// What goes first where there is too little room, unless the list is sorted by it.
const DROPPED: Column[] = ['pages', 'added', 'last_read', 'status_changed', 'series']
// Below this, a row is narrow: its cells are stacked under the comic.
const NARROW = 35

const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16

type Widths = Record<Measured, number>

/** In rem: what each column needs, and what a narrow row's status, and its date with its
 * label, need on a line. */
interface Measures {
  columns: Widths
  lines: Partial<Widths>
}

const UNMEASURED: Measures = { columns: WIDTHS, lines: {} }

/** The columns after the title's that there is room for. Those the list is sorted by go only
 * once no other can, the later sorts first, and the main one not at all. */
function shown(width: number, sorts: SortBy[], widths: Widths): Column[] {
  const sorted: Measured[] = sorts.map((by) => by.sort)
  if (width < NARROW) {
    return COLUMNS.filter((column) => column === 'status' || column === sorted[0])
  }
  let columns = COLUMNS
  const needed = () => columns.reduce((sum, column) => sum + widths[column] + GAP, widths.title)
  const goes = [
    ...DROPPED.filter((column) => !sorted.includes(column)),
    ...sorted.slice(1).reverse().filter((column) => DROPPED.includes(column as Column)),
  ]
  for (const column of goes) {
    if (needed() <= width) break
    columns = columns.filter((kept) => kept !== column)
  }
  return columns
}

const short = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
const full = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeStyle: 'short' })

/** Every month, at a day of two figures: between them, the widest dates there are. */
const DATES = Array.from({ length: 12 }, (_, month) => short.format(new Date(2028, month, 28, 12)))

/** The text on two lines, broken at each of its spaces in turn. */
function halves(text: string): string[] {
  const words = text.split(' ')
  if (words.length === 1) return [text]
  return words
    .slice(1)
    .map((_, n) => `${words.slice(0, n + 1).join(' ')}\n${words.slice(n + 1).join(' ')}`)
}

// The widest of what each column shows. A title and a series are cut short, so they have none.
const SAMPLES: Record<Measured, string[]> = {
  title: [],
  series: [],
  pages: [browse.pages(8888)],
  status: [browse.missing, browse.unreadable, browse.onPage(8888, 8888)],
  status_changed: DATES,
  last_read: DATES,
  added: DATES,
}

const HEADS: Record<Measured, string> = {
  title: browse.sorts.title,
  series: browse.sorts.series,
  pages: browse.pagesColumn,
  status: browse.statusColumn,
  status_changed: browse.sorts.status_changed,
  last_read: browse.sorts.last_read,
  added: browse.sorts.added,
}

const isSort = (column: Measured): column is Measured & Sort =>
  column !== 'pages' && column !== 'status'
const isDate = (column: Measured) => isSort(column) && column !== 'title' && column !== 'series'
const same = (a: Partial<Widths>, b: Partial<Widths>) => MEASURED.every((c) => a[c] === b[c])

/** How wide each column's text is in the fonts this page has, and a way to find that out: the
 * ruler draws it all, out of sight, and is watched for a change of font or text size. The rows
 * are grids of their own, so the columns can't size themselves to what they hold. */
function useRuler() {
  const ruler = useRef<HTMLDivElement>(null)
  const [measures, setMeasures] = useState(UNMEASURED)
  useLayoutEffect(() => {
    const measure = () => {
      const size = rem()
      const next = { columns: { ...WIDTHS }, lines: {} as Partial<Widths> }
      // A status may take two lines, so it needs only the narrowest of its ways to break.
      const statuses = new Map<string, number>()
      const widen = (into: Partial<Widths>, of: Measured, px: number) => {
        // Two pixels to spare, as a width is told in whole ones.
        into[of] = Math.max(into[of] ?? 0, (px + 2) / size)
      }
      for (const text of ruler.current!.querySelectorAll<HTMLElement>('span')) {
        const { column, line, sample } = text.dataset
        const px = text.offsetWidth || 0
        if (sample) {
          statuses.set(sample, Math.min(statuses.get(sample) ?? Infinity, px))
        } else {
          widen(column ? next.columns : next.lines, (column ?? line) as Measured, px)
        }
      }
      for (const px of statuses.values()) widen(next.columns, 'status', px)
      setMeasures((now) =>
        same(now.columns, next.columns) && same(now.lines, next.lines) ? now : next,
      )
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(ruler.current!.firstElementChild!)
    return () => observer.disconnect()
  }, [])
  const element = (
    <div ref={ruler} className="ruler" aria-hidden="true">
      {/* Drawn by the style sheet, so that none of it is text of the page. */}
      <div>
        {MEASURED.map((column) => (
          <Fragment key={column}>
            <span
              data-column={column}
              data-text={HEADS[column]}
              className={isSort(column) ? 'ruler-head ruler-sorts' : 'ruler-head'}
            />
            {SAMPLES[column].map((sample) =>
              column === 'status' ? (
                <Fragment key={sample}>
                  {halves(sample).map((two) => (
                    <span
                      key={two}
                      data-column={column}
                      data-sample={sample}
                      data-text={two}
                      className="ruler-head ruler-lines"
                    />
                  ))}
                  <span data-line={column} data-text={sample} className="ruler-head" />
                </Fragment>
              ) : (
                <Fragment key={sample}>
                  <span data-column={column} data-text={sample} />
                  {/* As a narrow row has it. */}
                  {isDate(column) && (
                    <span data-line={column} data-text={`${HEADS[column]} ${sample}`} />
                  )}
                </Fragment>
              ),
            )}
          </Fragment>
        ))}
      </div>
    </div>
  )
  return [measures, element] as const
}

/** A name in a series. Where there is too little room the name is cut, and not the volume and
 * number after it, which tell one comic of a series from the next. */
function Name({ text, numbering }: { text?: string; numbering?: string }) {
  if (!text || !numbering || !text.endsWith(` ${numbering}`)) return text
  return (
    <span className="name">
      <span className="name-cut">{text.slice(0, -numbering.length - 1)}</span>{' '}
      <span className="name-keep">{numbering}</span>
    </span>
  )
}

/** An empty cell: a dash, and words for it where the dash is not seen. */
function Nothing({ says }: { says: string }) {
  return (
    <>
      <span aria-hidden="true">–</span>
      <span className="visually-hidden">{says}</span>
    </>
  )
}

function When({ at, open }: { at: string | null; open: (event: MouseEvent) => void }) {
  if (!at) return <Nothing says={browse.never} />
  const date = new Date(at)
  return (
    // Over the row's link, so that it can say the whole date; a press still opens the comic.
    <time dateTime={at} title={full.format(date)} onClick={open} onAuxClick={open}>
      {short.format(date)}
    </time>
  )
}

interface SortProps {
  sort: Sort
  list: ListProps
}

function SortButton({ sort, list }: SortProps) {
  const button = useRef<HTMLButtonElement>(null)
  const { pressedRef } = list
  // Sorting draws the list again, and the button that was pressed with it.
  useEffect(() => {
    const wanted = pressedRef.current
    if (!wanted) return
    // A press can take away its own column, and then the title's header stands in.
    const here = button.current!.closest('[role="row"]')!
    const gone = sort === 'title' && !here.querySelector(`[data-sort="${wanted}"]`)
    if (wanted !== sort && !gone) return
    pressedRef.current = undefined
    // Only if nothing has it, or the heading, where trying again after a failure leaves it: the
    // person may have gone on to type while the list loaded.
    const at = document.activeElement!
    if (at === document.body || at.matches('main h1')) button.current!.focus({ preventScroll: true })
  }, [pressedRef, sort])
  const place = list.sorts.findIndex((by) => by.sort === sort)
  const by = list.sorts[place]
  const words = browse.sorts[sort].split(' ')
  const last = words.pop()
  const before = words.map((word) => `${word} `).join('')
  return (
    <button
      ref={button}
      type="button"
      data-sort={sort}
      data-sorted={by ? true : undefined}
      onClick={() => {
        pressedRef.current = sort
        list.onSort(sort)
      }}
    >
      <span>
        {before}
        {/* The indicator goes to a second line with the last word, never alone. */}
        <span className="sort-end">
          {last}
          <SortMark order={by?.order} place={list.sorts.length > 1 && by ? place + 1 : undefined} />
        </span>
      </span>
      {/* The main sort is said by the column's `aria-sort`, which only one column may have. */}
      {place > 0 && (
        <span className="visually-hidden">
          {browse.sortedToo(browse.ways[by!.order], place + 1)}
        </span>
      )}
    </button>
  )
}

function ColumnHeader({
  index,
  column,
  list,
}: {
  index: number
  column: Measured
  list: ListProps
}) {
  const sort = isSort(column) ? column : undefined
  const main = list.sorts[0]
  return (
    <div
      role="columnheader"
      aria-colindex={index}
      aria-sort={main && main.sort === sort ? browse.ways[main.order] : undefined}
    >
      {sort ? <SortButton sort={sort} list={list} /> : HEADS[column]}
    </div>
  )
}

const CLASSES: Partial<Record<Column, string>> = { series: 'cell-series', status: 'cell-state' }

export function ComicList(list: ListProps) {
  const [measures, ruler] = useRuler()
  /** In rem: the title, the series under it, and then the status and the sorted date, side by
   * side or one under the other, each on two lines where it must be. */
  const narrowRow = (width: number) => {
    const room = width - 0.5 // the row's padding
    const status = measures.lines.status ?? 0
    const date = measures.lines[list.sorts[0]?.sort as Column] ?? 0
    const lines = (text: number) => (text > room ? 2 : 1)
    const under = !date
      ? lines(status)
      : status + GAP + date <= room
        ? 1
        : lines(status) + lines(date)
    // 4 px above and below, the two lines of the comic, and 21 px a line under them.
    const needed = 0.5 + 1.35 + 1.25 + under * 1.3125
    return Math.max(5.5, Math.ceil(needed * 4) / 4)
  }
  const widths = measures.columns
  const ids = useId()
  const layout = (width: number): Layout => {
    const size = rem()
    const narrow = width < NARROW * size
    return { columns: 1, gap: 0, rowHeight: (narrow ? narrowRow(width / size) : 3.25) * size }
  }
  const table = (width: number): Table<ListItem> => {
    const size = rem()
    const narrow = width < NARROW * size
    const columns = shown(width / size, list.sorts, widths)
    return {
      columns: columns.length + 1,
      headHeight: 2.75 * size,
      template: narrow
        ? 'minmax(0, 1fr) auto'
        : [
            'minmax(0, 3fr)',
            ...columns.map((column) =>
              column === 'series' ? 'minmax(0, 2fr)' : `${widths[column]}rem`,
            ),
          ].join(' '),
      header: (
        <>
          {(['title', ...columns] as const).map((column, n) => (
            <ColumnHeader key={column} index={n + 1} column={column} list={list} />
          ))}
        </>
      ),
      cells: (item, index, link, open) => {
        const state = `${ids}${index}`
        // Under a title of its own is its place; without one, the title is the place.
        const numberingOf = {
          title: item?.detail ? undefined : item?.numbering,
          place: item?.detail ? item.numbering : undefined,
        }
        const series = () => {
          if (!item) return null
          // A narrow row has it under the title, and no room to repeat what the title says.
          if (narrow) {
            return item.detail ? (
              <Name text={item.detail} numbering={numberingOf.place} />
            ) : (
              <span className="visually-hidden">{item.series ?? browse.noSeries}</span>
            )
          }
          if (!item.series) return <Nothing says={browse.noSeries} />
          return <Name text={item.series} numbering={numberingOf.place} />
        }
        const cell = (column: Column) => {
          if (column === 'series') return series()
          if (!item) return null
          if (column === 'pages') return item.pages
          if (column === 'status') {
            return (
              <span id={state} className="state">
                {item.state}
              </span>
            )
          }
          const at = {
            status_changed: item.statusChanged,
            last_read: item.lastRead,
            added: item.added,
          }[column]
          return (
            <>
              {/* The header is out of sight of the date under the comic. */}
              {narrow && `${browse.sorts[column]} `}
              <When at={at} open={open} />
            </>
          )
        }
        return (
          <>
            <div role="gridcell" aria-colindex={1} className="cell-comic">
              {link(
                <>
                  <span className="line-title" title={item?.title}>
                    <Name text={item?.title} numbering={numberingOf.title} />
                  </span>
                  {/* Under the title where the series has no column. */}
                  {!columns.includes('series') && (
                    <>
                      {' '}
                      <span className="line-detail" title={item?.detail}>
                        <Name text={item?.detail} numbering={numberingOf.place} />
                      </span>
                    </>
                  )}
                </>,
                item && state,
                // Shown wherever in the row the pointer is on the link and no other text.
                item && [item.title, item.detail].filter(Boolean).join('\n'),
              )}
            </div>
            {columns.map((column, n) => (
              <div
                key={column}
                role="gridcell"
                aria-colindex={n + 2}
                className={CLASSES[column] ?? 'cell-fact'}
              >
                {cell(column)}
              </div>
            ))}
          </>
        )
      },
    }
  }
  return (
    <>
      {ruler}
      <VirtualGrid {...list} className="list" layout={layout} table={table} />
    </>
  )
}
