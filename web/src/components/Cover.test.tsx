import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { act, fireEvent, render } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { Cover } from './Cover'

const wait = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms)
  })

const url = '/api/comics/0/cover?v=f0'
const images = () => [...document.querySelectorAll('img')]
const image = () => images()[0]!
const requested = () => images().flatMap((img) => img.getAttribute('src') ?? [])

test('an unusually shaped cover is shown whole', () => {
  vi.useFakeTimers()
  render(<Cover src={url} title="Comic 0" />)
  wait(200)
  fireEvent.load(image())

  expect(image()).not.toHaveClass('unseen')
  const styles = readFileSync(join(import.meta.dirname, '..', 'styles.css'), 'utf8')
  const rule = styles.match(/\n\.cover img\s*{([^}]*)}/)?.[1]
  expect(rule).toMatch(/object-fit:\s*contain;/)
  expect(styles).not.toMatch(/object-fit:\s*cover/)
})

test("a cover that isn't ready retries, then appears", () => {
  vi.useFakeTimers()
  render(<Cover src={url} title="Comic 0" />)
  wait(200)
  expect(requested()).toEqual([url])
  expect(image()).toHaveClass('unseen')

  // A 202 has no picture in it, so the browser calls it an error.
  fireEvent.error(image())
  expect(requested()).toEqual([])
  wait(900)
  expect(requested()).toEqual([])
  wait(300)
  expect(requested()).toEqual([url])
  fireEvent.load(image())

  expect(image()).not.toHaveClass('unseen')
})

test('a cover that never comes is given up, with the title in its place', () => {
  vi.useFakeTimers()
  render(<Cover src={url} title="Comic 0" />)
  let tries = 0
  let waited = 0
  while (waited < 10 * 60_000) {
    wait(200)
    waited += 200
    const img = images()[0]
    if (img?.getAttribute('src')) {
      tries++
      fireEvent.error(img)
    }
  }

  expect(tries).toBeGreaterThan(3)
  expect(tries).toBeLessThan(10)
  expect(images()).toEqual([])
  expect(document.querySelector('.cover-title')).toHaveTextContent('Comic 0')
})

test('a comic with no fingerprint has no cover asked for', () => {
  vi.useFakeTimers()
  render(<Cover src={null} title="Comic 0" />)
  wait(1000)

  expect(images()).toEqual([])
  expect(document.querySelector('.cover-title')).toHaveTextContent('Comic 0')
})

test('a cover removed before its turn is never asked for', () => {
  vi.useFakeTimers()
  const covers = [0, 1, 2, 3, 4, 5].map((n) => `/api/comics/${n}/cover?v=q${n}`)
  const view = render(
    <>
      {covers.map((src) => (
        <Cover key={src} src={src} title="x" />
      ))}
    </>,
  )
  wait(200)
  expect(requested()).toEqual(covers.slice(0, 4))
  const asked = images()

  view.rerender(<Cover key={covers[5]} src={covers[5]!} title="x" />)
  wait(200)

  // Those that were loading are stopped, and their places go to the one still wanted.
  expect(asked.filter((img) => img.hasAttribute('src') && !img.isConnected)).toEqual([])
  expect(requested()).toEqual([covers[5]])
})

test('a cover out of view waits longer, so that one scrolled past is not asked for', () => {
  vi.useFakeTimers()
  // One no other test has loaded: those are in the browser's cache.
  const ahead = '/api/comics/76/cover?v=f76'
  const { rerender } = render(<Cover src={ahead} title="Comic 0" onScreen={false} />)
  wait(300)
  expect(requested()).toEqual([])
  // In view for less than the dwell, then out of it again: a flick.
  rerender(<Cover src={ahead} title="Comic 0" />)
  wait(50)
  rerender(<Cover src={ahead} title="Comic 0" onScreen={false} />)
  wait(400)
  expect(requested()).toEqual([])
  // The scrolling has stopped.
  wait(300)
  expect(requested()).toEqual([ahead])
})

test('a load under way is left alone when its cell moves out of view', () => {
  vi.useFakeTimers()
  const src = '/api/comics/77/cover?v=f77'
  const { rerender } = render(<Cover src={src} title="Comic 77" />)
  wait(200)
  const started = vi.spyOn(image(), 'removeAttribute')

  rerender(<Cover src={src} title="Comic 77" onScreen={false} />)

  expect(requested()).toEqual([src])
  expect(started).not.toHaveBeenCalled()
})

test('a cover far from view is not tried again until it is near once more', () => {
  vi.useFakeTimers()
  const src = '/api/comics/78/cover?v=f78'
  const { rerender } = render(<Cover src={src} title="Comic 78" />)
  wait(200)
  fireEvent.error(image())

  rerender(<Cover src={src} title="Comic 78" onScreen={false} near={false} />)
  wait(60_000)
  expect(requested()).toEqual([])

  rerender(<Cover src={src} title="Comic 78" />)
  wait(2000)
  expect(requested()).toEqual([src])
})

test('a cover that will never be drawn is asked for once, then given up', () => {
  vi.useFakeTimers()
  const src = '/api/comics/79/cover?v=f79'
  const view = render(<Cover src={src} title="Comic 79" retry={false} />)
  wait(200)

  fireEvent.error(image())

  expect(view.getByText('Comic 79')).toBeInTheDocument()
  expect(images()).toEqual([])
})

test('a cell far from view waits its whole dwell once it comes into view', () => {
  vi.useFakeTimers()
  const src = '/api/comics/80/cover?v=f80'
  const { rerender } = render(<Cover src={src} title="Comic 80" onScreen={false} near={false} />)
  wait(5000)

  rerender(<Cover src={src} title="Comic 80" />)
  wait(100)
  expect(requested()).toEqual([])
  wait(100)
  expect(requested()).toEqual([src])
})
