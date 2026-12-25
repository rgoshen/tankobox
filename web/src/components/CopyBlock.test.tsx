import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { CopyBlock } from './CopyBlock'

const COMMAND = 'docker exec -it tankobox tankobox reset-password'
const LINES = 'volumes:\n  - /path/to/your/comics:/libraries/comics'
const PRESS = 'Selected. Press Ctrl+C or Cmd+C to copy it.'

/** What the browser offers. Over plain HTTP at a home address there is no clipboard at all. */
function browser({ clipboard, execCommand }: { clipboard?: object; execCommand?: () => boolean }) {
  Object.defineProperty(navigator, 'clipboard', { value: clipboard, configurable: true })
  Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
}

/** A browser's own copy command: it raises the event that carries what is copied. */
function copyCommand(copied: string[]) {
  return () => {
    const event = new Event('copy', { bubbles: true, cancelable: true })
    Object.defineProperty(event, 'clipboardData', {
      value: { setData: (_type: string, data: string) => copied.push(data) },
    })
    document.dispatchEvent(event)
    return true
  }
}

const press = () =>
  act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Copy it' }))
    await Promise.resolve()
  })

/** On a page of its own, as the accessibility check expects. */
const show = (text: string) => {
  document.title = 'A command'
  return render(
    <main>
      <h1>A command</h1>
      <CopyBlock text={text} label="Copy it" />
    </main>,
  )
}

afterEach(() => {
  vi.useRealTimers()
  getSelection()?.removeAllRanges()
})

test('copies the exact text, says so once, and shows a tick for a moment', async () => {
  const writeText = vi.fn(() => Promise.resolve())
  browser({ clipboard: { writeText } })
  show(LINES)
  const button = screen.getByRole('button', { name: 'Copy it' })
  expect(button).toHaveAttribute('title', 'Copy it')
  expect(screen.getByRole('status')).toBeEmptyDOMElement()
  await expectNoViolations()

  vi.useFakeTimers()
  await press()

  expect(writeText).toHaveBeenCalledExactlyOnceWith(LINES)
  expect(screen.getByRole('status')).toHaveTextContent('Copied')
  expect(button.querySelector('[data-icon="done"]')).toBeInTheDocument()

  await act(() => vi.advanceTimersByTimeAsync(2000))

  expect(screen.getByRole('status')).toBeEmptyDOMElement()
  expect(button.querySelector('[data-icon="copy"]')).toBeInTheDocument()
})

test.each([
  ['there is no clipboard', undefined],
  ['the clipboard refuses', { writeText: () => Promise.reject(new Error('denied')) }],
])('when %s, copies the older way', async (_name, clipboard) => {
  const copied: string[] = []
  browser({ clipboard, execCommand: copyCommand(copied) })
  show(LINES)

  await press()

  expect(copied).toEqual([LINES])
  expect(screen.getByRole('status')).toHaveTextContent('Copied')
  expect(getSelection()?.toString()).toBe('')
})

test.each([
  ['the copy command is refused', () => false],
  ['the copy command copies nothing', () => true],
  ['there is no copy command', undefined],
])('when %s, selects the text and says how to copy it', async (_name, execCommand) => {
  browser({ execCommand })
  show(COMMAND)

  await press()

  expect(screen.getByRole('status')).toHaveTextContent(PRESS)
  expect(screen.queryByText('Copied')).not.toBeInTheDocument()
  expect(getSelection()?.toString()).toBe(COMMAND)
  await expectNoViolations()
})

test('a second copy is announced as news', async () => {
  browser({ clipboard: { writeText: () => Promise.resolve() } })
  show(COMMAND)
  const said = () => screen.getByRole('status').textContent

  await press()
  const first = said()
  await press()
  const second = said()
  await press()

  expect([first, second, said()]).toEqual(['Copied', 'Copied\u00a0', 'Copied'])
})
