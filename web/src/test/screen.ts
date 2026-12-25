import { screen } from '@testing-library/react'

export function heading(name: string | RegExp) {
  return screen.findByRole('heading', { level: 1, name })
}
