import { act, fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import { SearchBox } from './SearchBox'

const wait = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms)
  })

function show() {
  vi.useFakeTimers()
  const onSearch = vi.fn<(words: string) => void>()
  const view = render(<SearchBox value="" onSearch={onSearch} />)
  const box = screen.getByRole<HTMLInputElement>('searchbox', { name: 'Search' })
  const type = (value: string) => fireEvent.change(box, { target: { value } })
  return { onSearch, box, type, ...view }
}

test('searches once typing has paused for 250 ms', () => {
  const { onSearch, type } = show()

  type('sag')
  wait(200)
  type('saga')
  wait(249)
  expect(onSearch).not.toHaveBeenCalled()
  wait(1)

  expect(onSearch).toHaveBeenCalledExactlyOnceWith('saga')
})

test('waits for Japanese to be composed before searching', () => {
  const { onSearch, box, type } = show()

  fireEvent.compositionStart(box)
  for (const value of ['し', 'しn', 'しんg', 'しんげき']) {
    type(value)
    wait(1000)
  }
  fireEvent.submit(screen.getByRole('search'))
  expect(onSearch).not.toHaveBeenCalled()

  fireEvent.compositionEnd(box)
  wait(249)
  expect(onSearch).not.toHaveBeenCalled()
  wait(1)

  expect(onSearch).toHaveBeenCalledExactlyOnceWith('しんげき')
})

test('a value from outside does not replace what is being composed', () => {
  const { box, type, rerender, onSearch } = show()
  fireEvent.compositionStart(box)
  type('しん')

  rerender(<SearchBox value="saga" onSearch={onSearch} />)

  expect(box).toHaveValue('しん')
  fireEvent.compositionEnd(box)
  wait(250)
  expect(onSearch).toHaveBeenCalledExactlyOnceWith('しん')
})

test('the box is named as the query parameter it fills', () => {
  const { box } = show()

  expect(box).toHaveAttribute('name', 'q')
})
