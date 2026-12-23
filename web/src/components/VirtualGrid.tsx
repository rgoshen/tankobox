/** A grid of links that draws only the rows near the view, for lists of any length.
 *
 * It follows the ARIA layout grid: one tab stop, moved by the arrow keys. It remembers the
 * first item on screen and the item that has the tab stop, so that both are kept when the
 * number of columns changes and when the person comes back to the page.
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
import { keep, recall } from './places'

const OVERSCAN = 4

export interface Layout {
  columns: number
  rowHeight: number
  gap: number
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
}

interface GridProps<T extends { href: string }> extends Props<T> {
  className: string
  layout: (width: number) => Layout
  /** `near` is unset for the row kept for the focus alone, far from the view. */
  children: (item: T, onScreen: boolean, near: boolean) => ReactNode
}

const clamp = (value: number, last: number) => Math.max(0, Math.min(value, last))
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

  // The bar saying that part did not load stays at the foot, over the row the keys go to.
  const [foot, setFoot] = useState(0)

  const virtualizer = useWindowVirtualizer({
    count: rows,
    estimateSize: () => rowHeight,
    overscan: OVERSCAN,
    scrollMargin: margin,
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

  useLayoutEffect(() => {
    const element = grid.current!
    const measure = () => {
      // What is above the grid can change too, so where it starts is measured with it.
      setMargin(gridTop(element))
      const next = element.clientWidth
      if (!next || next === widthRef.current) return
      // Cells move to other rows and are made again, which loses the focus.
      refocus.current ||= element.contains(document.activeElement)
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
      to = remembered ? row + remembered.delta : 0
    } else if (delta >= 0) {
      to = row
    }
    if (to !== undefined) {
      window.scrollTo(0, to)
      // Read back, as the browser may not go as far.
      expected.current = window.scrollY
    }
    if (refocus.current) {
      refocus.current = false
      focusActive()
    }
  }, [measured, columns, rowHeight, virtualizer, remembered, focusActive])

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
      place.current.delta = past - row * rowHeight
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
    if (event.altKey || event.shiftKey) return
    const column = active % columns
    const rowStart = active - column
    const end = total - 1
    const page = Math.max(1, Math.floor(window.innerHeight / rowHeight)) * columns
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
      setFoot(document.querySelector<HTMLElement>('.load-error')?.offsetHeight ?? 0)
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

  return (
    <div
      ref={grid}
      role="grid"
      aria-label={label}
      aria-rowcount={rows}
      aria-colcount={columns}
      className={`virtual ${className}`}
      style={{ height: rows * rowHeight }}
      onKeyDown={onKeyDown}
    >
      {virtualizer.getVirtualItems().map(({ index: row }) => (
        <div
          key={row}
          role="row"
          aria-rowindex={row + 1}
          className="virtual-row"
          style={{
            top: row * rowHeight,
            height: rowHeight,
            gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
            columnGap: gap,
          }}
        >
          {Array.from({ length: Math.min(columns, total - row * columns) }, (_, column) => {
            const index = row * columns + column
            const item = getItem(index)
            const onScreen = !!range && row >= range.startIndex && row <= range.endIndex
            const near =
              !!range && row >= range.startIndex - OVERSCAN && row <= range.endIndex + OVERSCAN
            return (
              <div key={index} role="gridcell" aria-colindex={column + 1}>
                {/* The same element before and after the item arrives, so it keeps focus. */}
                <a
                  href={item?.href}
                  tabIndex={index === active ? 0 : -1}
                  onFocus={() => setChosen(index)}
                  onClick={(event) => onClick(event, index)}
                >
                  {item
                    ? props.children(item, onScreen, near)
                    : props.failed?.(index)
                      ? strings.notLoaded
                      : strings.loading}
                </a>
              </div>
            )
          })}
        </div>
      ))}
    </div>
  )
}
