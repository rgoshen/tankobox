/** Comics as a table, one a row, with headers that say and change the order. On a narrow screen
 * a row has the comic's two lines, and under them only what says how far it is read, and what it
 * is sorted by. */
import {
  type MouseEvent,
  type RefObject,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
} from 'react'

import type { Sort, SortBy } from '../browsing'
import { strings } from '../strings'
import type { CoverItem } from './CoverGrid'
import {
  type Column,
  GAP,
  HEADS,
  isSort,
  type Measured,
  type Measures,
  NARROW,
  rem,
  short,
  shown,
} from './listColumns'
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
  /** From `useRuler`, which the page draws so that it has them before the comics come. */
  measures: Measures
  onSort: (sort: Sort) => void
  /** The sort whose header was pressed, for its button to take the focus back once drawn. */
  focusRef: RefObject<Sort | 'row' | undefined>
}

/** A name in a series. Where there is too little room the name is cut, and not the volume and
 * number after it, which tell one comic of a series from the next. Only numbers too long to
 * leave the start of the name are cut too. */
function Name({ text, numbering }: { text?: string; numbering?: string }) {
  if (!text || !numbering || !text.endsWith(` ${numbering}`)) return text
  const name = text.slice(0, -numbering.length - 1)
  return (
    <span className="name">
      <span className="name-start">
        {/* By its own script, so that either way it is the end that is cut. */}
        <span className="name-cut" dir="auto">
          {name}
        </span>
      </span>{' '}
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

const full = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeStyle: 'short' })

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
  /** Whether room is kept for a place number before there is one, so that nothing moves. */
  roomy: boolean
}

function SortButton({ sort, list, roomy }: SortProps) {
  const button = useRef<HTMLButtonElement>(null)
  const { focusRef } = list
  // Sorting draws the list again, and the button that was pressed with it.
  useEffect(() => {
    const wanted = focusRef.current
    // A row's focus is the grid's to give.
    if (!wanted || wanted === 'row') return
    // A press can take away its own column, and then the title's header stands in.
    const here = button.current!.closest('[role="row"]')!
    const gone = sort === 'title' && !here.querySelector(`[data-sort="${wanted}"]`)
    if (wanted !== sort && !gone) return
    focusRef.current = undefined
    // Only if nothing has it, or the heading, where trying again after a failure leaves it: the
    // person may have gone on to type while the list loaded.
    const at = document.activeElement!
    if (at === document.body || at.matches('main h1')) button.current!.focus({ preventScroll: true })
  }, [focusRef, sort])
  // A column that a press or a narrower window drops hands its focus to the title's header.
  useLayoutEffect(() => {
    const element = button.current!
    return () => {
      if (sort === 'title' || document.activeElement !== element) return
      const row = element.closest('[role="row"]')!
      row.querySelector<HTMLElement>('[data-sort="title"]')!.focus({ preventScroll: true })
    }
  }, [sort])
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
        focusRef.current = sort
        list.onSort(sort)
      }}
    >
      <span>
        {before}
        {/* The indicator goes to a second line with the last word, never alone. */}
        <span className="sort-end">
          {last}
          <SortMark
            order={by?.order}
            place={list.sorts.length > 1 && by ? place + 1 : undefined}
            roomy={roomy || list.sorts.length > 1}
          />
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
  roomy,
}: {
  index: number
  column: Measured
  list: ListProps
  roomy: boolean
}) {
  const sort = isSort(column) ? column : undefined
  const main = list.sorts[0]
  return (
    <div
      role="columnheader"
      aria-colindex={index}
      aria-sort={main && main.sort === sort ? browse.ways[main.order] : undefined}
    >
      {sort ? <SortButton sort={sort} list={list} roomy={roomy} /> : HEADS[column]}
    </div>
  )
}

const CLASSES: Partial<Record<Column, string>> = { series: 'cell-series', status: 'cell-state' }

export function ComicList(list: ListProps) {
  const { measures } = list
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
            <ColumnHeader
              key={column}
              index={n + 1}
              column={column}
              list={list}
              roomy={!narrow}
            />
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
  return <VirtualGrid {...list} className="list" layout={layout} table={table} />
}
