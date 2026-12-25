/** A server with one comic to read, its pages, and the controls to look at it by. */
import { fireEvent, screen } from '@testing-library/react'
import { expect, vi } from 'vitest'

import { installBlobUrls, picture } from './pages'
import { type ComicDetail, detail, json, library, Server } from './server'

export interface Options {
  comic?: Partial<ComicDetail>
  type?: 'comics' | 'manga'
  /** Pages wider than they are tall. */
  wide?: number[]
}

export function withPages({ comic, type = 'comics', wide = [] }: Options = {}) {
  installBlobUrls()
  const server = new Server()
  server.libraries = [library({ type })]
  const state = {
    comic: detail({
      page_count: 24,
      reading_direction: type === 'manga' ? 'rtl' : 'ltr',
      ...comic,
    }),
  }
  const count = state.comic.page_count ?? 0
  server.on('GET', '/api/comics/1', () => json(state.comic))
  server.on('GET', '/api/comics/1/pages', () =>
    json(
      Array.from({ length: count }, (_, index) => ({
        index,
        width: wide.includes(index) ? 1600 : 800,
        height: 1200,
      })),
    ),
  )
  for (let n = 0; n < count; n++) server.on('GET', `/api/comics/1/pages/${n}`, () => picture())
  server.on('PUT', '/api/comics/1/progress', (request) => {
    const { page, finished } = request.body as { page: number; finished?: boolean }
    const was = state.comic.progress
    const progress = {
      page,
      finished: finished ?? (!!was?.finished || page === count - 1),
      status: 'in_progress' as const,
      status_changed_at: null, last_read_at: '2026-05-01T00:00:00Z',
    }
    state.comic = { ...state.comic, progress }
    return json(progress)
  })

  /** The pages asked for, in order, by their index. */
  const asked = () =>
    server.requests.flatMap((r) => {
      const found = /^\/api\/comics\/1\/pages\/(\d+)\?/.exec(r.url)
      return found ? [Number(found[1])] : []
    })
  return { server, state, asked }
}

/** The descriptions of the pictures on screen, from the left. */
export const onScreen = () =>
  [...document.querySelectorAll<HTMLImageElement>('.spread img')].map((img) => img.alt)

export const where = () => screen.getByTestId('where').textContent

export async function showing(text: string): Promise<void> {
  await vi.waitFor(() => expect(where()).toBe(text))
}

export const stage = () => document.querySelector<HTMLElement>('.stage')!

/** A click or tap at a share of the window's width. */
export function tap(at: number): void {
  const point = { pointerId: 1, isPrimary: true, clientX: window.innerWidth * at, clientY: 300 }
  fireEvent.pointerDown(stage(), point)
  fireEvent.pointerUp(stage(), point)
  fireEvent.click(stage(), point)
}

/** A finger drawn across the page, as shares of the window's width. */
export function swipe(from: number, to: number, down = 0): void {
  const point = (at: number, y: number) => ({
    pointerId: 1,
    isPrimary: true,
    pointerType: 'touch',
    clientX: window.innerWidth * at,
    clientY: y,
  })
  fireEvent.pointerDown(stage(), point(from, 300))
  fireEvent.pointerMove(stage(), point(to, 300 + down))
  fireEvent.pointerUp(stage(), point(to, 300 + down))
}
