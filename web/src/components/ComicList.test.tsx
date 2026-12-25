import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'

import { expectNoViolations } from '../test/axe'
import { setGridWidth } from '../test/layout'
import { UNMEASURED } from './listColumns'
import { ComicList, type ListItem } from './ComicList'

const item = (index: number): ListItem => ({
  href: `/comics/${index}`,
  title: `Comic ${index}`,
  cover: null,
  detail: 'Saga #3',
  series: 'Saga #3',
  pages: '20 pages',
  status: 'Read',
  state: 'Read',
  statusChanged: null,
  lastRead: null,
  added: '2026-03-04T12:00:00Z',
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
        sorts={[{ sort: 'series', order: 'asc' }]}
        measures={UNMEASURED}
        onSort={() => {}}
        pressedRef={{ current: undefined }}
      />
    </main>,
  )
  return { user, onOpen }
}

const link = (index: number) => screen.getByRole('link', { name: `Comic ${index}` })

test('draws only the rows near the view, each with what is known of the comic', async () => {
  show()

  expect(screen.getAllByRole('link').length).toBeLessThan(100)
  // The header is a row too.
  expect(screen.getByRole('grid')).toHaveAttribute('aria-rowcount', '20001')
  expect(screen.getByRole('grid')).toHaveAttribute('aria-colcount', '7')
  expect(link(0)).toHaveAccessibleName('Comic 0')
  expect(screen.getAllByRole('gridcell')[1]).toHaveTextContent('Saga #3')
  expect(link(0)).toHaveAccessibleDescription('Read')
  await expectNoViolations()
})

test('is used with the keyboard', async () => {
  const { user, onOpen } = show(500)

  // The sort buttons of the header come first, then one stop in the list.
  for (let stop = 0; stop < 5; stop++) await user.tab()
  expect(screen.getByRole('button', { name: 'Date added' })).toHaveFocus()
  await user.tab()
  expect(link(0)).toHaveFocus()
  await user.keyboard('{ArrowDown}{ArrowDown}{ArrowUp}')
  expect(link(1)).toHaveFocus()
  await user.keyboard('{End}')
  expect(link(499)).toHaveFocus()
  await user.keyboard('{Home}{ArrowDown}{Enter}')

  expect(onOpen).toHaveBeenCalledExactlyOnceWith(1)
})

test('rows are taller on a phone, where what is known goes on two lines', () => {
  show(10)
  const height = () => parseFloat(screen.getAllByRole('row')[1]!.style.height)
  const wide = height()

  setGridWidth(358)

  expect(height()).toBeGreaterThan(wide)
  expect(wide).toBeGreaterThanOrEqual(44)
})
