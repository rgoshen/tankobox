import { vi } from 'vitest'

import type { components } from '../api-types'

export type Library = components['schemas']['Library']
export type Job = components['schemas']['JobWithFailures']
export type ComicDetail = components['schemas']['ComicDetail']

export function detail(changes: Partial<ComicDetail> = {}): ComicDetail {
  return {
    id: 1,
    library_id: 1,
    relative_path: 'Saga/Saga 005.cbz',
    format: 'cbz',
    size: 52_428_800,
    modified_at: '2026-02-03T12:00:00Z',
    added_at: '2026-03-04T12:00:00Z',
    page_count: 20,
    fingerprint: 'f1',
    file_status: 'present',
    status_reason: null,
    reading_direction: 'ltr',
    progress: null,
    fields: {},
    reads: [],
    ...changes,
  }
}

export const field = (value: string) => ({ value, source: 'file', locked: false })

export function library(changes: Partial<Library> = {}): Library {
  return {
    id: 1,
    name: 'Shelf',
    type: 'comics',
    path: 'comics',
    status: 'online',
    writable: true,
    writable_reason: null,
    comic_count: 12,
    pending_missing: 0,
    ...changes,
  }
}

export function job(changes: Partial<Job> = {}): Job {
  return {
    id: 1,
    kind: 'scan',
    state: 'running',
    done: 0,
    total: 0,
    message: '',
    library_id: 1,
    created_at: '2026-01-01T00:00:00Z',
    failure_count: 0,
    failures: [],
    ...changes,
  }
}

export type Comic = components['schemas']['ComicItem']

export function comic(changes: Partial<Comic> = {}): Comic {
  const id = changes.id ?? 1
  return {
    id,
    library_id: 1,
    title: `Comic ${id}`,
    series: null,
    volume: null,
    number: null,
    file_name: `comic-${id}.cbz`,
    page_count: 20,
    file_status: 'present',
    fingerprint: `f${id}`,
    reading_direction: 'ltr',
    progress: null,
    added_at: '2026-03-04T12:00:00Z',
    read_count: 0,
    ...changes,
  }
}

function statuses(c: Comic): string[] {
  const read = c.progress?.finished ? 'read' : c.progress?.page ? 'in_progress' : 'unread'
  return [read, c.file_status]
}

export interface Request {
  method: string
  url: string
  headers: Headers
  body: unknown
  /** Whether it goes on if the page is closed. */
  keepalive: boolean
  signal?: AbortSignal
}

type Handler = (request: Request) => Response | Promise<Response>

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

/** An in-memory Tankobox behind `fetch`. Change its fields, or override a route. */
export class Server {
  setupNeeded = false
  signedIn = true
  libraries: Library[] = []
  jobs: Job[] = []
  comics: Comic[] = []
  /** The folders in each path. */
  folders: Record<string, string[]> = { '': ['comics', 'manga'], comics: [], manga: [] }
  /** Whether there are files directly in the libraries folder. */
  topFiles = false
  requests: Request[] = []
  private routes = new Map<string, Handler>()

  constructor() {
    vi.stubGlobal('fetch', (url: string, init: RequestInit = {}) =>
      Promise.resolve(this.answer(url, init)),
    )
  }

  on(method: string, path: string, handler: Handler): void {
    this.routes.set(`${method} ${path}`, handler)
  }

  sent(method: string, path: string): Request[] {
    return this.requests.filter((r) => r.method === method && r.url.split('?')[0] === path)
  }

  /** The query of each request to a path, in order. */
  asked(path: string): URLSearchParams[] {
    return this.sent('GET', path).map((r) => new URLSearchParams(r.url.split('?')[1]))
  }

  private answer(url: string, init: RequestInit): Response | Promise<Response> {
    const request: Request = {
      method: init.method ?? 'GET',
      url,
      headers: new Headers(init.headers),
      body: typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
      keepalive: !!init.keepalive,
      signal: init.signal ?? undefined,
    }
    this.requests.push(request)
    const [path = '', query] = url.split('?')
    const key = `${request.method} ${path}`
    const override = this.routes.get(key)
    if (override) return override(request)

    if (key === 'GET /api/setup') return json({ needed: this.setupNeeded })
    if (key === 'POST /api/setup') {
      this.setupNeeded = false
      this.signedIn = true
      return json({ username: (request.body as { username: string }).username }, 201)
    }
    if (key === 'POST /api/login') {
      this.signedIn = true
      return json({ username: 'sam' })
    }
    if (!this.signedIn) return json({ detail: 'Sign in first.' }, 401)
    if (key === 'GET /api/me') return json({ username: 'sam' })
    if (key === 'POST /api/logout') {
      this.signedIn = false
      return new Response(null, { status: 204 })
    }
    if (key === 'GET /api/about') return json({ version: '0.1.0' })
    if (key === 'GET /api/libraries') return json(this.libraries)
    const newest = [...this.jobs].sort((a, b) => b.id - a.id)
    if (key === 'GET /api/jobs') {
      return json(newest.slice(0, Number(new URLSearchParams(query).get('limit') ?? 50)))
    }
    if (key === 'GET /api/jobs/latest-scans') {
      const seen = new Set<number | null>()
      // As the server does: a running scan first, otherwise the newest.
      const ranked = [...newest].sort(
        (a, b) => Number(b.state === 'running') - Number(a.state === 'running'),
      )
      return json(
        ranked.filter((j) => {
          if (j.kind !== 'scan' || seen.has(j.library_id)) return false
          seen.add(j.library_id)
          return true
        }),
      )
    }
    if (key === 'GET /api/comics') return json(this.listed(new URLSearchParams(query)))
    if (key === 'GET /api/series') return json(this.series(new URLSearchParams(query)))
    if (key === 'GET /api/folders') {
      const at = new URLSearchParams(query).get('path') ?? ''
      const names = this.folders[at]
      if (!names) return json({ detail: "That folder doesn't exist." }, 422)
      return json({
        path: at,
        folders: names.map((name) => ({ name, path: at ? `${at}/${name}` : name })),
        mounted: this.topFiles || (this.folders['']?.length ?? 0) > 0,
      })
    }
    return json({ detail: 'Not Found' }, 404)
  }

  private series(query: URLSearchParams) {
    query.set('limit', String(this.comics.length))
    const offset = Number(query.get('offset') ?? 0)
    query.delete('offset')
    const groups = new Map<string | null, Comic[]>()
    for (const c of this.listed(query).items) {
      groups.set(c.series, [...(groups.get(c.series) ?? []), c])
    }
    const items = [...groups].map(([series, comics]) => ({
      series,
      count: comics.length,
      unread: comics.filter((c) => !c.progress?.finished).length,
      cover_comic_id: comics[0]!.id,
      cover_fingerprint: comics[0]!.fingerprint,
    }))
    return { total: items.length, items: items.slice(offset, offset + 200) }
  }

  /** Enough of the server's filtering to tell whether the app asked for the right thing. */
  private listed(query: URLSearchParams) {
    const q = query.get('q')?.toLowerCase()
    const status = query.get('status')
    const found = this.comics.filter(
      (c) =>
        (!query.has('library') || c.library_id === Number(query.get('library'))) &&
        (!q || `${c.title} ${c.series} ${c.file_name}`.toLowerCase().includes(q)) &&
        (!status || statuses(c).includes(status)) &&
        (!query.has('series') || (c.series ?? '') === query.get('series')),
    )
    const offset = Number(query.get('offset') ?? 0)
    const limit = Number(query.get('limit') ?? 50)
    return { total: found.length, items: found.slice(offset, offset + limit) }
  }
}
