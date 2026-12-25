/** The pages on screen. */
import { useLayoutEffect, useRef } from 'react'

import { errorText, strings } from '../strings'
import type { Size } from './spreads'
import type { Page, Wanted } from './usePreload'

const text = strings.reader

interface Props {
  pages: (Wanted & { size: Size; page: Page | undefined })[]
  onRetry: (url: string) => void
}

export function Spread({ pages, onRetry }: Props) {
  return (
    <div className="spread">
      {pages.map(({ index, url, size, page }) => (
        <Slot key={index} index={index} size={size} page={page} onRetry={() => onRetry(url)} />
      ))}
    </div>
  )
}

interface SlotProps {
  index: number
  size: Size
  page: Page | undefined
  onRetry: () => void
}

function place(slot: HTMLElement, image: HTMLImageElement, alt: string, size: Size): void {
  image.alt = alt
  image.style.width = `${size.width}px`
  image.style.height = `${size.height}px`
  if (slot.firstChild !== image) slot.replaceChildren(image)
}

/** One page. Its picture is the very element that was decoded ahead, put in place in one go,
 * so that the one before stays until this one can be drawn. */
function Slot({ index, size, page, onRetry }: SlotProps) {
  const slot = useRef<HTMLDivElement>(null)
  const image = page?.state === 'ready' ? page.image : undefined
  const broken = page?.state === 'ready' && page.broken

  useLayoutEffect(() => {
    if (!image) return
    const alt = broken ? text.broken(index + 1) : text.page(index + 1)
    place(slot.current!, image, alt, size)
  }, [image, broken, index, size])

  if (page?.state === 'failed') {
    return (
      <div className="page-failed" role="alert">
        <p>{text.failed(index + 1)}</p>
        <p>{errorText(page.error)}</p>
        <button type="button" onClick={onRetry}>
          {strings.tryAgain}
        </button>
      </div>
    )
  }
  return <div ref={slot} className="slot" data-page={index} />
}
