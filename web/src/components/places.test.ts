import { expect, test, vi } from 'vitest'

const place = (anchor: number) => ({ anchor, delta: 10, active: anchor + 1 })

/** The module as a reloaded page has it: nothing in memory. */
async function reloaded() {
  vi.resetModules()
  return import('./places')
}

test('a place is still there after a reload', async () => {
  const before = await reloaded()
  before.keep('entry', place(600))

  const after = await reloaded()

  expect(after.recall('entry')).toEqual(place(600))
  expect(after.recall('another')).toBeUndefined()
})

test('only the latest places are kept', async () => {
  const before = await reloaded()
  for (let n = 0; n < 80; n++) before.keep(`entry ${n}`, place(n))
  // Used again, so it is not the oldest.
  before.keep('entry 31', place(31))
  before.keep('one more', place(0))

  const after = await reloaded()

  expect(after.recall('entry 29')).toBeUndefined()
  expect(after.recall('entry 30')).toBeUndefined()
  expect(after.recall('entry 31')).toEqual(place(31))
  expect(after.recall('one more')).toEqual(place(0))
})

test('a browser that stores nothing still remembers while the page is open', async () => {
  const refuse = () => {
    throw new DOMException('denied', 'SecurityError')
  }
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse)
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse)
  const places = await reloaded()

  places.keep('entry', place(5))

  expect(places.recall('entry')).toEqual(place(5))
  vi.restoreAllMocks()
})

test('something else stored under its name is ignored', async () => {
  sessionStorage.setItem('tankobox.places', '{"not": "a list"}')

  const places = await reloaded()

  expect(places.recall('entry')).toBeUndefined()
})

test('a stored place of the wrong shape is dropped, and the others kept', async () => {
  const good = place(3)
  sessionStorage.setItem(
    'tankobox.places',
    JSON.stringify([
      ['text', { ...good, anchor: '3' }],
      ['missing', { anchor: 1, delta: 2 }],
      ['null', null],
      ['infinite', { ...good, delta: null }],
      ['half an index', { ...good, active: 0.5 }],
      ['negative index', { ...good, anchor: -1 }],
      ['half an anchor', { ...good, anchor: 1.5 }],
      ['unsafe', { ...good, active: 2 ** 53 }],
      // Not entries at all, which must not take the good one with them.
      null,
      7,
      'ab',
      [],
      [5, good],
      ['good', good],
    ]),
  )

  const places = await reloaded()

  const bad = ['text', 'missing', 'null', 'infinite']
  bad.push('half an index', 'negative index', 'half an anchor', 'unsafe')
  for (const key of bad) expect(places.recall(key)).toBeUndefined()
  expect(places.recall('good')).toEqual(good)
})
