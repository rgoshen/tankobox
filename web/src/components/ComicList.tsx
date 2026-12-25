/** Comics as a table, one a row, with headers that say and change the order. On a narrow screen
 * a row has the comic's two lines, and under them only what says how far it is read, and what it
 * is sorted by. */
import {
  Fragment,
  type MouseEvent,
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'

import type { Order, Sort } from '../browsing'
import { strings } from '../strings'
import type { CoverItem } from './CoverGrid'
import { type Layout, type Props, type Table, VirtualGrid } from './VirtualGrid'

const browse = strings.browse

export interface ListItem extends CoverItem {
  pages?: string
  /** What is wrong with it, or else how far it has been read. */
  state: string
  statusChanged: string | null
  lastRead: string | null
  added: string
}

export interface ListProps extends Props<ListItem> {
  sort: Sort
  order: Order
  onSort: (sort: Sort) => void
  /** The sort whose header was pressed, for its button to take the focus back once drawn. */
  pressedRef: RefObject<Sort | undefined>
}

type Column = 'pages' | 'status' | 'status_changed' | 'last_read' | 'added'
const COLUMNS: Column[] = ['pages', 'status', 'status_changed', 'last_read', 'added']
// In rem, what each column has unless its text needs more. The comic's column has what is
// left, and no less than its own.
const WIDTHS: Record<Column, number> = {
  pages: 5,
  status: 8,
  status_changed: 8.25,
  last_read: 8.25,
  added: 8.25,
}
const COMIC = 14
const GAP = 0.75
// What goes first where there is too little room, unless the list is sorted by it.
const DROPPED: Column[] = ['pages', 'added', 'last_read', 'status_changed']
// Below this, a row is narrow: its cells are stacked under the comic.
const NARROW = 35

const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16

type Widths = Record<Column, number>

/** In rem: what each column needs, and what a date's label and date need side by side. */
interface Measures {
  columns: Widths
  lines: Partial<Widths>
}

const UNMEASURED: Measures = { columns: WIDTHS, lines: {} }

function shown(width: number, sort: Sort, widths: Widths): Column[] {
  if (width < NARROW) {
    return COLUMNS.filter((column) => column === 'status' || column === sort)
  }
  let columns = COLUMNS
  const needed = () => columns.reduce((sum, column) => sum + widths[column] + GAP, COMIC)
  for (const column of DROPPED) {
    if (needed() <= width) break
    if (column !== sort) columns = columns.filter((kept) => kept !== column)
  }
  return columns
}

const short = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
const full = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeStyle: 'short' })

/** Every month, at a day of two figures: between them, the widest dates there are. */
const DATES = Array.from({ length: 12 }, (_, month) => short.format(new Date(2028, month, 28, 12)))

// The widest of what each column shows. A status is not here, as it takes a second line.
const SAMPLES: Record<Column, string[]> = {
  pages: [browse.pages(8888)],
  status: [],
  status_changed: DATES,
  last_read: DATES,
  added: DATES,
}

const isDate = (column: Column) => column !== 'pages' && column !== 'status'
const same = (a: Partial<Widths>, b: Partial<Widths>) => COLUMNS.every((c) => a[c] === b[c])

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
      for (const text of ruler.current!.querySelectorAll<HTMLElement>('span')) {
        const { column, line } = text.dataset
        const into: Partial<Widths> = column ? next.columns : next.lines
        const of = (column ?? line) as Column
        // Two pixels to spare, as a width is told in whole ones.
        into[of] = Math.max(into[of] ?? 0, ((text.offsetWidth || 0) + 2) / size)
      }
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
        {COLUMNS.map((column) => (
          <Fragment key={column}>
            <span
              data-column={column}
              data-text={isDate(column) ? browse.sorts[column] : LABELS[column]}
              className={isDate(column) ? 'ruler-head ruler-sorted' : 'ruler-head'}
            />
            {SAMPLES[column].map((sample) => (
              <Fragment key={sample}>
                <span data-column={column} data-text={sample} />
                {/* As a narrow row has it. */}
                {isDate(column) && (
                  <span data-line={column} data-text={`${browse.sorts[column]} ${sample}`} />
                )}
              </Fragment>
            ))}
          </Fragment>
        ))}
      </div>
    </div>
  )
  return [measures, element] as const
}

function When({ at, open }: { at: string | null; open: (event: MouseEvent) => void }) {
  if (!at) {
    return (
      <>
        <span aria-hidden="true">–</span>
        <span className="visually-hidden">{browse.never}</span>
      </>
    )
  }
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
  /** Set where the column's header can't say which of its buttons sorts the list. */
  says?: boolean
}

function SortButton({ sort, list, says }: SortProps) {
  const button = useRef<HTMLButtonElement>(null)
  const { pressedRef } = list
  // Sorting draws the list again, and the button that was pressed with it.
  useEffect(() => {
    if (pressedRef.current !== sort) return
    pressedRef.current = undefined
    // Only if nothing has it, or the heading, where trying again after a failure leaves it: the
    // person may have gone on to type while the list loaded.
    const at = document.activeElement!
    if (at === document.body || at.matches('main h1')) button.current!.focus({ preventScroll: true })
  }, [pressedRef, sort])
  return (
    <button
      ref={button}
      type="button"
      data-sorted={list.sort === sort || undefined}
      onClick={() => {
        pressedRef.current = sort
        list.onSort(sort)
      }}
    >
      {browse.sorts[sort]}
      {list.sort === sort && <span aria-hidden="true">{list.order === 'asc' ? '▲' : '▼'}</span>}
      {says && list.sort === sort && (
        <span className="visually-hidden">{browse.sortedAs(browse.names[list.order])}</span>
      )}
    </button>
  )
}

function ColumnHeader({
  index,
  sorts,
  list,
  children,
}: {
  index: number
  sorts: Sort[]
  list: ListProps
  children?: ReactNode
}) {
  const sorted = sorts.includes(list.sort)
  return (
    <div
      role="columnheader"
      aria-colindex={index}
      aria-sort={sorted ? (list.order === 'asc' ? 'ascending' : 'descending') : undefined}
    >
      {children ??
        sorts.map((sort, n) => (
          <Fragment key={sort}>
            {n > 0 && <span aria-hidden="true">/</span>}
            <SortButton sort={sort} list={list} says={sorts.length > 1} />
          </Fragment>
        ))}
    </div>
  )
}

const LABELS = { pages: browse.pagesColumn, status: browse.statusColumn }

export function ComicList(list: ListProps) {
  const [measures, ruler] = useRuler()
  const widths = measures.columns
  const ids = useId()
  // A narrow row has two lines, and three where the sorted date's label can't share one with it.
  const layout = (width: number): Layout => {
    const size = rem()
    const narrow = width < NARROW * size
    // Less the row's padding.
    const wraps = (measures.lines[list.sort as Column] ?? 0) * size > width - 0.5 * size
    return { columns: 1, gap: 0, rowHeight: (narrow ? (wraps ? 6.75 : 5.5) : 3.25) * size }
  }
  const table = (width: number): Table<ListItem> => {
    const size = rem()
    const narrow = width < NARROW * size
    const columns = shown(width / size, list.sort, widths)
    return {
      columns: columns.length + 1,
      headHeight: 2.75 * size,
      template: narrow
        ? 'minmax(0, 1fr) auto'
        : ['minmax(0, 1fr)', ...columns.map((column) => `${widths[column]}rem`)].join(' '),
      header: (
        <>
          <ColumnHeader index={1} sorts={['title', 'series']} list={list} />
          {columns.map((column, n) =>
            column === 'pages' || column === 'status' ? (
              <ColumnHeader key={column} index={n + 2} sorts={[]} list={list}>
                {LABELS[column]}
              </ColumnHeader>
            ) : (
              <ColumnHeader key={column} index={n + 2} sorts={[column]} list={list} />
            ),
          )}
        </>
      ),
      cells: (item, index, link, open) => {
        const state = `${ids}${index}`
        const cell = (column: Column) => {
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
                    {item?.title}
                  </span>{' '}
                  <span className="line-detail">{item?.detail}</span>
                </>,
                item && state,
              )}
            </div>
            {columns.map((column, n) => (
              <div
                key={column}
                role="gridcell"
                aria-colindex={n + 2}
                className={column === 'status' ? 'cell-state' : 'cell-fact'}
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
