/** The list's columns: what they are, how wide its texts are in this page's fonts, and so which
 * of them there is room for. The list draws by it, and the page round it asks it whether every
 * sort has a header to press. */
import { Fragment, useLayoutEffect, useRef, useState } from 'react'

import type { Sort, SortBy } from '../browsing'
import { strings } from '../strings'

const browse = strings.browse

export type Column = 'series' | 'pages' | 'status' | 'status_changed' | 'last_read' | 'added'
/** The columns after the title's, in order. */
const COLUMNS: Column[] = ['series', 'pages', 'status', 'status_changed', 'last_read', 'added']
export type Measured = 'title' | Column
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
export const GAP = 0.75
// What goes first where there is too little room, unless the list is sorted by it.
const DROPPED: Column[] = ['pages', 'added', 'last_read', 'status_changed', 'series']
// Below this, a row is narrow: its cells are stacked under the comic.
export const NARROW = 35

export const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16

type Widths = Record<Measured, number>

/** In rem: what each column needs, and what a narrow row's status, and its date with its
 * label, need on a line. */
export interface Measures {
  columns: Widths
  lines: Partial<Widths>
}

export const UNMEASURED: Measures = { columns: WIDTHS, lines: {} }

/** The columns after the title's that there is room for. Those the list is sorted by go only
 * once no other can, the later sorts first, and the main one not at all. */
export function shown(width: number, sorts: SortBy[], widths: Widths): Column[] {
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

export const short = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })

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

export const HEADS: Record<Measured, string> = {
  title: browse.sorts.title,
  series: browse.sorts.series,
  pages: browse.pagesColumn,
  status: browse.statusColumn,
  status_changed: browse.sorts.status_changed,
  last_read: browse.sorts.last_read,
  added: browse.sorts.added,
}

export const isSort = (column: Measured): column is Measured & Sort =>
  column !== 'pages' && column !== 'status'
const isDate = (column: Measured) => isSort(column) && column !== 'title' && column !== 'series'
const same = (a: Partial<Widths>, b: Partial<Widths>) => MEASURED.every((c) => a[c] === b[c])

/** How wide each column's text is in the fonts this page has, and a way to find that out: the
 * ruler draws it all, out of sight, and is watched for a change of font or text size. The rows
 * are grids of their own, so the columns can't size themselves to what they hold. */
export function useRuler() {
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

/** Whether every column that can be sorted by has its header, in a page so many rem wide. */
export function allSortsHeaded(width: number, measures: Measures): boolean {
  const columns: Measured[] = ['title', ...shown(width, [], measures.columns)]
  return MEASURED.filter(isSort).every((column) => columns.includes(column))
}
