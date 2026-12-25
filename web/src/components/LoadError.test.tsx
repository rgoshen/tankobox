import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'

import { ApiError } from '../api'
import { LoadError } from './LoadError'

test('says what went wrong and tries again, leaving the focus in the list', async () => {
  const onRetry = vi.fn()
  const view = render(
    <main>
      <div className="virtual">
        <a tabIndex={0}>Not loaded</a>
      </div>
      <LoadError error={new ApiError(500, 'Broken.')} onRetry={onRetry} />
    </main>,
  )

  expect(screen.getByRole('alert')).not.toBeEmptyDOMElement()
  await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }))

  expect(onRetry).toHaveBeenCalledOnce()
  // The button goes while the page is fetched.
  expect(view.getByText('Not loaded')).toHaveFocus()
})

/** Where there is no list, so that the focus has only the heading to go to. */
function page(error: Error, retried: boolean) {
  return (
    <main>
      <h1 tabIndex={-1}>Comics</h1>
      <input aria-label="Search" />
      <LoadError error={error} onRetry={() => {}} takesFocus retried={retried} />
    </main>
  )
}

test('a second failure so quick that nothing was drawn between has the focus again', async () => {
  const user = userEvent.setup()
  const { rerender } = render(page(new Error('first'), false))
  const again = screen.getByRole('button', { name: 'Try again' })
  expect(again).toHaveFocus()

  await user.keyboard('{Enter}')
  expect(screen.getByRole('heading')).toHaveFocus()
  rerender(page(new Error('second'), true))

  expect(again).toHaveFocus()
})

test('a second failure leaves the focus with someone who has moved on', async () => {
  const user = userEvent.setup()
  const { rerender } = render(page(new Error('first'), false))
  await user.keyboard('{Enter}')
  const search = screen.getByRole('textbox', { name: 'Search' })
  await user.click(search)

  rerender(page(new Error('second'), true))

  expect(search).toHaveFocus()
})

test('trying again leaves the focus on the heading until there is an answer', async () => {
  const user = userEvent.setup()
  const error = new Error('first')
  const { rerender } = render(page(error, false))
  await user.keyboard('{Enter}')

  // Drawn once more before the button goes.
  rerender(page(error, true))

  expect(screen.getByRole('heading')).toHaveFocus()
})
