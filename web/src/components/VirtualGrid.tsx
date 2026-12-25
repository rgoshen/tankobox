/** A grid of links that draws only the rows near the view, for lists of any length.
 *
 * It follows the ARIA layout grid: one tab stop, moved by the arrow keys. It remembers the
 * first item on screen and the item that has the tab stop, so that both are kept when the
 * number of columns changes and when the person comes back to the page.
 *
 * As a table it has a row of column headers, which stays at the top of the window, and each row
 * after it is one item, its cells drawn by the caller.
 */
import { defaultRangeExtractor, type Range, useWindowVirtualizer } from '@tanstack/react-virtual'
import {
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'
import { flushSync } from 'react-dom'

import { strings } from '../strings'
import { keep, recall, TOP } from './places'

const OVERSCAN = 4

export interface Layout {
  columns: number
  rowHeight: number
  gap: number
}

export interface Table<T> {
  columns: number
  /** `grid-template-columns` of the header and of every row. */
  template: string
  headHeight: number
  /** The cells of the header. */
  header: ReactNode
  /** The cells of a row. `link` draws the item's link, which goes in the first of them, and
   * `open` opens the item on a press that the link doesn't get. */
  cells: (
    item: T | undefined,
    index: number,
    link: (content: ReactNode, describedBy?: string, hover?: string) => ReactNode,
    open: (event: MouseEvent) => void,
  ) => ReactNode
}

export interface Props<T extends { href: string }> {
  label: string
  total: number
  /** None while the item is still being fetched. */
  getItem: (index: number) => T | undefined
  /** Whether an item still missing is not coming. */
  failed?: (index: number) => boolean
  onOpen: (index: number) => void
  /** The items drawn, and the one with the tab stop, which must be kept available. */
  onRangeChange: (first: number, last: number, active: number) => void
  /** Names the history entry. Leave it out to remember nothing. */
  memoryKey?: string
  /** Whether the items shown are still those of before, the ones asked for being on their way. */
  busy?: boolean
  /** Told what had the focus in a grid that is being taken away. */
  onLeave?: (focused: Element) => void
  /** Asked once the grid is drawn whether its item with the tab stop should take the focus. */
  arrive?: () => boolean
}

interface GridProps<T extends { href: string }> extends Props<T> {
  className: string
  layout: (width: number) => Layout
  /** Draws the items as the rows of a table, of one column in `layout`. */
  table?: (width: number) => Table<T>
  /** `near` is unset for the row kept for the focus alone, far from the view. */
  children?: (item: T, onScreen: boolean, near: boolean) => ReactNode
}

const clamp = (value: number, last: number) => Math.max(0, Math.min(value, last))
const barHeight = () => document.querySelector<HTMLElement>('.load-error')?.offsetHeight ?? 0
const gridTop = (grid: HTMLElement) => grid.getBoundingClientRect().top + window.scrollY

export function VirtualGrid<T extends { href: string }>(props: GridProps<T>) {
  const { label, total, getItem, onOpen, onRangeChange, memoryKey, className } = props
  const grid = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [margin, setMargin] = useState(0)
  const [remembered] = useState(() => (memoryKey ? recall(memoryKey) : undefined))
  const [chosen, setChosen] = useState(remembered?.active ?? 0)
  const active = clamp(chosen, total - 1)

  const { columns, rowHeight, gap } = width
    ? props.layout(width)
    : { columns: 1, rowHeight: 1, gap: 0 }
  const rows = width ? Math.ceil(total / columns) : 0
  const activeRow = Math.floor(active / columns)
  const table = width ? props.table?.(width) : undefined
  // The header covers the top of the window once the list is scrolled to it.
  const head = table?.headHeight ?? 0

  // The bar saying that part did not load stays at the foot, over the row the keys go to.
  const [foot, setFoot] = useState(0)

  const virtualizer = useWindowVirtualizer({
    count: rows,
    estimateSize: () => rowHeight,
    overscan: OVERSCAN,
    scrollMargin: margin + head,
    scrollPaddingStart: head,
    scrollPaddingEnd: foot,
    initialOffset: () => window.scrollY,
    useFlushSync: false,
    // The row with the tab stop is always drawn, or focus would be lost as it left the view.
    rangeExtractor: useCallback(
      (range: Range) => {
        const drawn = defaultRangeExtractor(range)
        if (activeRow >= range.count || drawn.includes(activeRow)) return drawn
        return [...drawn, activeRow].sort((a, b) => a - b)
      },
      [activeRow],
    ),
  })
  const range = virtualizer.range

  const place = useRef(remembered ?? { anchor: 0, delta: -1, active: 0 })
  const widthRef = useRef(0)
  const placed = useRef(false)
  const expected = useRef<number>(undefined)
  const refocus = useRef(false)
  const key = useRef(memoryKey)

  const focusActive = useCallback(() => {
    grid.current?.querySelector<HTMLElement>('a[tabindex="0"]')?.focus({ preventScroll: true })
  }, [])

  const remember = useCallback(() => {
    if (key.current) keep(key.current, place.current)
  }, [])

  // As refs, so that new functions don't run the effects again, which would move the page.
  const leave = useRef(props.onLeave)
  const arrive = useRef(props.arrive)
  useLayoutEffect(() => {
    leave.current = props.onLeave
    arrive.current = props.arrive
  })
  // Before the elements are taken out of the page, while one of them can still have the focus.
  useLayoutEffect(() => {
    const element = grid.current!
    return () => {
      const focused = document.activeElement
      if (focused && element.contains(focused)) leave.current?.(focused)
    }
  }, [])

  useLayoutEffect(() => {
    const element = grid.current!
    const measure = () => {
      // What is above the grid can change too, so where it starts is measured with it.
      setMargin(gridTop(element))
      const next = element.clientWidth
      if (!next || next === widthRef.current) return
      // Cells move to other rows and are made again, which loses the focus of a link. A
      // header's button keeps it, or hands it to another header.
      const focused = document.activeElement
      if (focused !== document.body) {
        refocus.current = !!focused?.matches('a') && element.contains(focused)
      }
      widthRef.current = next
      setWidth(next)
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    observer.observe(document.body)
    return () => observer.disconnect()
  }, [])

  // When the rows change size: put the remembered item back where it was.
  const measured = width > 0
  useLayoutEffect(() => {
    if (!measured) return
    virtualizer.measure()
    const top = gridTop(grid.current!)
    const { anchor, delta } = place.current
    const row = top + Math.floor(anchor / columns) * rowHeight
    let to: number | undefined
    if (!placed.current) {
      placed.current = true
      to = remembered ? Math.max(0, row + remembered.delta) : 0
      // Opened anew, and so at the top: the default would mean just above the grid.
      if (!remembered) {
        place.current.delta = TOP
        remember()
      }
    } else if (delta >= 0) {
      to = row
    }
    if (to !== undefined) {
      window.scrollTo(0, to)
      // Read back, as the browser may not go as far.
      expected.current = window.scrollY
    }
    if (refocus.current || arrive.current?.()) {
      refocus.current = false
      focusActive()
    }
  }, [measured, columns, rowHeight, virtualizer, remembered, remember, focusActive])

  useEffect(() => {
    const onScroll = () => {
      const ours = expected.current === window.scrollY
      expected.current = undefined
      const element = grid.current!
      // A scroll while the width is changing is the page reflowing, not the person.
      if (ours || element.clientWidth !== widthRef.current) return
      const past = window.scrollY - gridTop(element)
      const row = Math.max(0, Math.floor(past / rowHeight))
      place.current.anchor = row * columns
      place.current.delta = window.scrollY ? past - row * rowHeight : TOP
      remember()
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [columns, rowHeight, remember])

  useEffect(() => {
    key.current = memoryKey
    place.current.active = active
    remember()
  }, [memoryKey, active, remember])

  // Set by the keys, so that nothing else ever takes the focus.
  const wanted = useRef(false)
  useLayoutEffect(() => {
    if (!wanted.current) return
    wanted.current = false
    focusActive()
  }, [active, focusActive])

  const first = range ? Math.max(0, (range.startIndex - OVERSCAN) * columns) : 0
  const last = range
    ? clamp((range.endIndex + OVERSCAN + 1) * columns - 1, total - 1)
    : 0
  useEffect(() => onRangeChange(first, last, active), [first, last, active, onRangeChange])

  const onKeyDown = (event: KeyboardEvent) => {
    // Only from an item: a header's button keeps its keys.
    if (event.altKey || event.shiftKey || !(event.target as Element).matches('a')) return
    const column = active % columns
    const rowStart = active - column
    const end = total - 1
    // A page is what can be seen whole, between the header and any bar at the foot.
    const free = window.innerHeight - head - barHeight()
    const page = Math.max(1, Math.floor(free / rowHeight)) * columns
    let next: number
    if (event.ctrlKey || event.metaKey) {
      if (event.key === 'Home') next = 0
      else if (event.key === 'End') next = end
      else return
    } else {
      switch (event.key) {
        case 'ArrowRight':
          next = active + 1
          break
        case 'ArrowLeft':
          next = active - 1
          break
        case 'ArrowDown':
          next = rowStart + columns > end ? active : Math.min(active + columns, end)
          break
        case 'ArrowUp':
          next = active < columns ? active : active - columns
          break
        // In a list of one column, a row's ends are the item itself.
        case 'Home':
          next = columns === 1 ? 0 : rowStart
          break
        case 'End':
          next = columns === 1 ? end : rowStart + columns - 1
          break
        case 'PageDown':
          next = active + page > end ? Math.min(end - (end % columns) + column, end) : active + page
          break
        case 'PageUp':
          next = active < page ? column : active - page
          break
        default:
          return
      }
    }
    next = clamp(next, end)
    // An arrow with nowhere to go scrolls the page, as anywhere else. The other keys would
    // take the page far from the item with the focus.
    if (next === active && event.key.startsWith('Arrow')) return
    event.preventDefault()
    if (next === active) return
    wanted.current = true
    // Drawn at once, so that the virtualiser knows of the bar before it scrolls.
    flushSync(() => {
      setFoot(barHeight())
      setChosen(next)
    })
    virtualizer.scrollToIndex(Math.floor(next / columns))
  }

  const onClick = (event: MouseEvent, index: number) => {
    // With a modifier or another button, the browser opens a tab or a window.
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    if (getItem(index)) onOpen(index)
  }

  const open = (event: MouseEvent, index: number) => {
    const item = getItem(index)
    if (!item || event.button > 1) return
    const elsewhere =
      event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey
    if (elsewhere) window.open(item.href, '_blank', 'noopener')
    else onOpen(index)
  }

  const link = (index: number, content: ReactNode, describedBy?: string, hover?: string) => {
    const item = getItem(index)
    return (
      // The same element before and after the item arrives, so it keeps focus.
      <a
        href={item?.href}
        tabIndex={index === active ? 0 : -1}
        aria-describedby={describedBy}
        title={hover}
        onFocus={() => setChosen(index)}
        onClick={(event) => onClick(event, index)}
      >
        {item ? content : props.failed?.(index) ? strings.notLoaded : strings.loading}
      </a>
    )
  }

  const body = virtualizer.getVirtualItems().map(({ index: row }) => (
    <div
      key={row}
      role="row"
      aria-rowindex={row + (table ? 2 : 1)}
      className="virtual-row"
      style={{
        top: row * rowHeight,
        height: rowHeight,
        gridTemplateColumns: table?.template ?? `repeat(${columns}, minmax(0, 1fr))`,
        columnGap: table ? undefined : gap,
      }}
    >
      {table
        ? table.cells(
            getItem(row),
            row,
            (content, describedBy, hover) => link(row, content, describedBy, hover),
            (event) => open(event, row),
          )
        : Array.from({ length: Math.min(columns, total - row * columns) }, (_, column) => {
            const index = row * columns + column
            const item = getItem(index)
            const onScreen = !!range && row >= range.startIndex && row <= range.endIndex
            const near =
              !!range && row >= range.startIndex - OVERSCAN && row <= range.endIndex + OVERSCAN
            return (
              <div key={index} role="gridcell" aria-colindex={column + 1}>
                {link(index, item && props.children?.(item, onScreen, near))}
              </div>
            )
          })}
    </div>
  ))

  return (
    <div
      ref={grid}
      role="grid"
      aria-label={label}
      aria-rowcount={table ? rows + 1 : rows}
      aria-colcount={table?.columns ?? columns}
      aria-busy={props.busy || undefined}
      className={`virtual ${className}`}
      style={{ height: head + rows * rowHeight }}
      onKeyDown={onKeyDown}
    >
      {table ? (
        <>
          <div
            role="row"
            aria-rowindex={1}
            className="virtual-head"
            style={{ height: head, gridTemplateColumns: table.template }}
          >
            {table.header}
          </div>
          <div role="rowgroup" className="virtual-body">
            {body}
          </div>
        </>
      ) : (
        body
      )}
    </div>
  )
}
