import { describe, expect, test, vi } from 'vitest'

import { api, ApiError, safeReturnPath, setUnauthorizedHandler } from './api'
import { errorText, strings } from './strings'
import { json, Server } from './test/server'

const busy = () => json({ detail: 'busy', code: 'database_busy' }, 503, { 'Retry-After': '2' })

describe('api', () => {
  test('marks every request as coming from Tankobox', async () => {
    const server = new Server()

    await api('/api/libraries')
    await api('/api/logout', { method: 'POST' })

    expect(server.requests.map((r) => r.headers.get('X-Tankobox'))).toEqual(['1', '1'])
  })

  test('sends a body as JSON', async () => {
    const server = new Server()

    await api('/api/login', { method: 'POST', json: { username: 'sam' } })

    expect(server.requests[0]?.headers.get('Content-Type')).toBe('application/json')
    expect(server.requests[0]?.body).toEqual({ username: 'sam' })
  })

  test('throws the status, the message and the code', async () => {
    const server = new Server()
    server.on('POST', '/api/jobs/1/cancel', () =>
      json({ detail: 'That job has already ended.', code: 'job_not_cancellable' }, 409),
    )

    const failure = await api('/api/jobs/1/cancel', { method: 'POST' }).catch((e: unknown) => e)

    expect(failure).toBeInstanceOf(ApiError)
    expect(failure).toMatchObject({
      status: 409,
      message: 'That job has already ended.',
      code: 'job_not_cancellable',
    })
  })

  test('tries a busy database again, after the time it asks for', async () => {
    vi.useFakeTimers()
    const server = new Server()
    let tries = 0
    server.on('GET', '/api/libraries', () => (++tries < 3 ? busy() : json([])))

    const answer = api('/api/libraries')
    await vi.advanceTimersByTimeAsync(1999)
    expect(tries).toBe(1)
    await vi.advanceTimersByTimeAsync(2001)

    await expect(answer).resolves.toEqual([])
    expect(tries).toBe(3)
  })

  test('gives up on a database that stays busy', async () => {
    vi.useFakeTimers()
    const server = new Server()
    server.on('GET', '/api/libraries', busy)

    const answer = expect(api('/api/libraries')).rejects.toMatchObject({ code: 'database_busy' })
    await vi.advanceTimersByTimeAsync(60_000)

    await answer
    expect(server.requests).toHaveLength(4)
  })

  test('does not try another 503 again', async () => {
    const server = new Server()
    server.on('GET', '/api/libraries', () => json({ detail: 'no' }, 503))

    await expect(api('/api/libraries')).rejects.toMatchObject({ status: 503 })
    expect(server.requests).toHaveLength(1)
  })

  test('reports a 401 to the handler, unless the caller expects it', async () => {
    const server = new Server()
    server.signedIn = false
    const handler = vi.fn()
    setUnauthorizedHandler(handler)

    await expect(api('/api/me', { expect401: true })).rejects.toMatchObject({ status: 401 })
    expect(handler).not.toHaveBeenCalled()
    await expect(api('/api/me')).rejects.toMatchObject({ status: 401 })
    expect(handler).toHaveBeenCalledOnce()
  })

  test('says the server can’t be reached when it can’t', async () => {
    vi.stubGlobal('fetch', () => Promise.reject(new TypeError('failed')))

    const failure = await api('/api/me').catch((e: unknown) => e)

    expect(errorText(failure)).toBe(strings.errors.unreachable)
  })
})

describe('the path to return to after signing in', () => {
  test.each(['/add', '/', '/comic/3?page=2#top'])('keeps %s', (path) => {
    expect(safeReturnPath(path)).toBe(path)
  })

  test.each([
    'https://elsewhere.example/',
    '//elsewhere.example/',
    // Addresses that can't be parsed at all.
    '//',
    '//:99999',
    '/\\elsewhere.example/',
    '/..//elsewhere.example/',
    '/\t/elsewhere.example/',
    'javascript:alert(1)',
    'add',
    '/login?from=%2Fadd',
    '/setup',
    '',
    undefined,
    42,
  ])('refuses %s', (path) => {
    expect(safeReturnPath(path)).toBe('/')
  })
})

describe('error text', () => {
  test('a known code has its own words', () => {
    expect(errorText(new ApiError(409, 'x', 'job_not_cancellable'))).toBe(
      strings.errors.codes.job_not_cancellable,
    )
  })

  test('a library’s reason is shown as it is', () => {
    expect(errorText(new ApiError(422, 'That folder doesn’t exist.'))).toBe(
      'That folder doesn’t exist.',
    )
  })

  test.each([
    new ApiError(422, 'body.password: String should have at least 12 characters'),
    new ApiError(500, 'Traceback'),
    new Error('boom'),
  ])('nothing technical is shown: %s', (error) => {
    expect(errorText(error)).toBe(strings.errors.generic)
  })
})
