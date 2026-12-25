/** Requests to the Tankobox API. */

export class ApiError extends Error {
  /** 0 when the server could not be reached. */
  readonly status: number
  /** Stable, where the server gives one. */
  readonly code: string | undefined
  readonly retryAfter: number | undefined

  constructor(status: number, message: string, code?: string, retryAfter?: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.retryAfter = retryAfter
  }
}

export interface ApiInit extends Omit<RequestInit, 'body' | 'headers'> {
  /** Sent as the JSON body. */
  json?: unknown
  /** A 401 is an answer here, not a session that has ended. */
  expect401?: boolean
}

// A locked database changed nothing, so the same request can safely be sent again.
const BUSY_TRIES = 4
const LONGEST_WAIT_SECONDS = 5

let unauthorized: () => void = () => {}

/** What to do when a request finds there is no session: go to login. */
export function setUnauthorizedHandler(handler: () => void): void {
  unauthorized = handler
}

async function failure(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown; code?: unknown }
  const retryAfter = Number(response.headers.get('Retry-After') ?? NaN)
  return new ApiError(
    response.status,
    typeof body.detail === 'string' ? body.detail : '',
    typeof body.code === 'string' ? body.code : undefined,
    Number.isFinite(retryAfter) ? retryAfter : undefined,
  )
}

async function send(path: string, init: ApiInit): Promise<Response> {
  const { json, ...request } = init
  const headers: Record<string, string> = { 'X-Tankobox': '1' }
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  try {
    return await fetch(path, {
      ...request,
      headers,
      body: json === undefined ? undefined : JSON.stringify(json),
    })
  } catch (error) {
    if (request.signal?.aborted) throw error
    throw new ApiError(0, 'The server could not be reached.')
  }
}

/** A request that was answered. Anything else is thrown as an ``ApiError``. */
export async function request(path: string, init: ApiInit = {}): Promise<Response> {
  for (let tries = 1; ; tries++) {
    const response = await send(path, init)
    if (response.ok) return response
    const error = await failure(response)
    if (error.code === 'database_busy' && tries < BUSY_TRIES) {
      const seconds = Math.min(error.retryAfter ?? 1, LONGEST_WAIT_SECONDS)
      await new Promise((resolve) => setTimeout(resolve, seconds * 1000))
      init.signal?.throwIfAborted()
      continue
    }
    if (error.status === 401 && !init.expect401) unauthorized()
    throw error
  }
}

export async function api<T>(path: string, init: ApiInit = {}): Promise<T> {
  const response = await request(path, init)
  return (response.status === 204 ? undefined : await response.json()) as T
}

/** Where to go after signing in: a page of this app, or the start. Never another site. */
export function safeReturnPath(from: unknown): string {
  // Backslashes and control characters are read by browsers in ways a check here would not be.
  // eslint-disable-next-line no-control-regex
  if (typeof from !== 'string' || !from.startsWith('/') || /[\\\u0000-\u001f]/.test(from)) return '/'
  const here = 'http://tankobox.invalid'
  let url: URL
  try {
    url = new URL(from, here)
  } catch {
    return '/' // For example "//", which names no host.
  }
  const path = url.pathname
  if (url.origin !== here || path.startsWith('//') || path === '/login' || path === '/setup') {
    return '/'
  }
  return path + url.search + url.hash
}
