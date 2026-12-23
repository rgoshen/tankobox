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
