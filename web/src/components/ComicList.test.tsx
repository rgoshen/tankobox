import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { setGridWidth } from '../test/layout'
import { ComicList, type ListItem } from './ComicList'

const item = (index: number): ListItem => ({
  href: `/comics/${index}`,
  title: `Comic ${index}`,
  cover: null,
  detail: 'Saga #3',
  pages: '20 pages',
  status: 'Read',
})

function show(total = 20_000) {
  document.title = 'Comics'
  const onOpen = vi.fn()
  const user = userEvent.setup()
  render(
    <main>
      <ComicList
        label="Comics"
        total={total}
        getItem={item}
        onOpen={onOpen}
        onRangeChange={() => {}}
      />
    </main>,
  )
  return { user, onOpen }
}

const link = (index: number) => screen.getByRole('link', { name: new RegExp(`^Comic ${index} `) })

test('draws only the rows near the view, each with what is known of the comic', async () => {
  show()

  expect(screen.getAllByRole('link').length).toBeLessThan(100)
  expect(screen.getByRole('grid')).toHaveAttribute('aria-rowcount', '20000')
  expect(screen.getByRole('grid')).toHaveAttribute('aria-colcount', '1')
  expect(link(0)).toHaveAccessibleName('Comic 0 Saga #3 20 pages Read')
  await expectNoViolations()
})

test('is used with the keyboard', async () => {
  const { user, onOpen } = show(500)

  await user.tab()
  await user.keyboard('{ArrowDown}{ArrowDown}{ArrowUp}')
  expect(link(1)).toHaveFocus()
  await user.keyboard('{End}')
  expect(link(499)).toHaveFocus()
  await user.keyboard('{Home}{ArrowDown}{Enter}')

  expect(onOpen).toHaveBeenCalledExactlyOnceWith(1)
})

test('rows are taller on a phone, where what is known goes on two lines', () => {
  show(10)
  const height = () => parseFloat(screen.getAllByRole('row')[0]!.style.height)
  const wide = height()

  setGridWidth(358)

  expect(height()).toBeGreaterThan(wide)
  expect(wide).toBeGreaterThanOrEqual(44)
})
