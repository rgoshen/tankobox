import { expect, test } from 'vitest'

import { queueCover } from './coverQueue'

test('those on screen load first, however long the others have waited', () => {
  const started: string[] = []
  const ask = (name: string, onScreen: boolean) =>
    queueCover(
      () => onScreen,
      () => started.push(name),
    )
  const busy = ['a', 'b', 'c', 'd'].map((name) => ask(name, true))
  const ahead = ask('ahead', false)
  const seen = ask('seen', true)
  expect(started).toEqual(['a', 'b', 'c', 'd'])

  busy[0]!()
  expect(started.at(-1)).toBe('seen')
  busy[1]!()
  expect(started.at(-1)).toBe('ahead')

  for (const release of [...busy, ahead, seen]) release()
})
