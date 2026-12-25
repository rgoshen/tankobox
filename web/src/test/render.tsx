import { createMemoryHistory } from '@tanstack/react-router'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { createApp } from '../app'

export function renderApp(path = '/') {
  const user = userEvent.setup()
  const history = createMemoryHistory({ initialEntries: [path] })
  const app = createApp({ history })
  const view = render(app.element)
  return { user, history, ...app, ...view }
}
