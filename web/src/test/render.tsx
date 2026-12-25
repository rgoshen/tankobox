import { createMemoryHistory, type RouterHistory } from '@tanstack/react-router'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { createApp } from '../app'

export function renderApp(at: string | RouterHistory = '/') {
  const user = userEvent.setup()
  const history = typeof at === 'string' ? createMemoryHistory({ initialEntries: [at] }) : at
  const app = createApp({ history })
  const view = render(app.element)
  return { user, history, ...app, ...view }
}
