import { beforeEach, expect, test, vi } from 'vitest'

import { installBlobUrls, picture } from '../test/pages'
import { AT_ONCE, PageLoader, pickWidth } from './usePreload'

interface Asked {
  url: string
  signal: AbortSignal
  answer: (response: Response) => void
}

let asked: Asked[]
let live: Set<string>

beforeEach(() => {
  asked = []
  live = installBlobUrls().live
  vi.stubGlobal(
    'fetch',
    (url: string, init: RequestInit) =>
      new Promise<Response>((resolve, reject) => {
        const signal = init.signal!
        signal.addEventListener('abort', () => reject(new DOMException('', 'AbortError')))
        asked.push({ url, signal, answer: resolve })
      }),
  )
})

const urls = (...pages: number[]) => pages.map((n) => `/page/${n}`)
const answer = (url: string, response = picture()) =>
  asked.findLast((a) => a.url === url)!.answer(response)
const settled = (loader: PageLoader, url: string) =>
  vi.waitFor(() => expect(loader.get(url)?.state).not.toBe('loading'))

test('no more than six are asked for at once, the first wanted first', async () => {
  const loader = new PageLoader()

  loader.want(urls(1, 2, 3, 4, 5, 6, 7, 8))
  expect(AT_ONCE).toBe(6)
  expect(asked.map((a) => a.url)).toEqual(urls(1, 2, 3, 4, 5, 6))

  answer('/page/3')
  await settled(loader, '/page/3')

  expect(asked.map((a) => a.url)).toEqual(urls(1, 2, 3, 4, 5, 6, 7))
  expect(loader.get('/page/3')).toMatchObject({ state: 'ready', broken: false })
})

test('what a jump made useless is cancelled and freed, and what is kept is not', async () => {
  const loader = new PageLoader()
  loader.want(urls(1, 2, 3))
  answer('/page/1')
  answer('/page/2')
  await settled(loader, '/page/1')
  await settled(loader, '/page/2')

  loader.want(urls(20, 21), urls(1))

  expect(asked.find((a) => a.url === '/page/3')!.signal.aborted).toBe(true)
  expect(loader.get('/page/1')?.state).toBe('ready')
  expect(loader.get('/page/2')).toBeUndefined()
  expect(loader.get('/page/3')).toBeUndefined()
  expect(live.size).toBe(1)
  expect(asked.map((a) => a.url).slice(3)).toEqual(urls(20, 21))

  loader.dispose()

  expect(live.size).toBe(0)
  expect(asked.slice(3).every((a) => a.signal.aborted)).toBe(true)
})

test('a page that fails says why, is left alone, and is asked for again when told', async () => {
  const loader = new PageLoader()
  loader.want(urls(1))
  answer(
    '/page/1',
    new Response(JSON.stringify({ detail: 'Changed.', code: 'file_changed' }), { status: 409 }),
  )
  await settled(loader, '/page/1')

  expect(loader.get('/page/1')).toMatchObject({
    state: 'failed',
    error: { status: 409, code: 'file_changed' },
  })
  loader.want(urls(1))
  expect(asked).toHaveLength(1)

  loader.retry('/page/1')

  expect(asked).toHaveLength(2)
})

test("the server's placeholder is marked, and a picture that can't be decoded is a failure", async () => {
  const loader = new PageLoader()
  loader.want(urls(1))
  answer('/page/1', picture({ 'X-Page-Error': '1' }))
  await settled(loader, '/page/1')
  expect(loader.get('/page/1')).toMatchObject({ state: 'ready', broken: true })

  vi.spyOn(HTMLImageElement.prototype, 'decode').mockRejectedValueOnce(new Error('EncodingError'))
  loader.want(urls(2))
  answer('/page/2')
  await settled(loader, '/page/2')

  expect(loader.get('/page/2')).toMatchObject({ state: 'failed', error: { code: 'undecodable' } })
})

test('the smallest width that covers the drawn size at the screen’s density is asked for', () => {
  expect(pickWidth(390, 1)).toBe(800)
  expect(pickWidth(390, 3)).toBe(1200)
  expect(pickWidth(800, 1)).toBe(800)
  expect(pickWidth(801, 1)).toBe(1200)
  expect(pickWidth(1700, 2)).toBe(2400)
})

const of = (v: string, page = 1) => `/page/${page}?width=800&v=${v}`

test.each([
  ['"v1:new-0-800"', 'failed'],
  ['W/"v1:new-0-800"', 'failed'],
  ['"v1:old-0-800"', 'ready'],
  ['W/"v1:old-0-800"', 'ready'],
])('a page the server names %s, asked for of another file or this one, is %s', async (etag, state) => {
  const loader = new PageLoader()
  loader.want([of('v1:old')])
  answer(of('v1:old'), picture({ ETag: etag }))
  await settled(loader, of('v1:old'))

  expect(loader.get(of('v1:old'))?.state).toBe(state)
  if (state === 'failed') {
    expect(loader.get(of('v1:old'))).toMatchObject({ error: { code: 'file_changed' } })
  }
})

test('a page the comic no longer has means its file was replaced', async () => {
  const loader = new PageLoader()
  loader.want([of('v1:old', 12)])
  answer(
    of('v1:old', 12),
    new Response(JSON.stringify({ detail: 'No page.', code: 'page_not_found' }), { status: 404 }),
  )
  await settled(loader, of('v1:old', 12))

  expect(loader.get(of('v1:old', 12))).toMatchObject({ error: { code: 'file_changed' } })
})
