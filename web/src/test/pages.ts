/** Page pictures without a browser: each blob URL remembers which request it answered. */
import { vi } from 'vitest'

export function installBlobUrls(): { live: Set<string> } {
  const live = new Set<string>()
  let made = 0
  URL.createObjectURL = vi.fn(() => {
    const url = `blob:test/${++made}`
    live.add(url)
    return url
  })
  URL.revokeObjectURL = vi.fn((url: string) => void live.delete(url))
  return { live }
}

export const picture = (headers: Record<string, string> = {}) =>
  new Response('picture', { headers: { 'Content-Type': 'image/jpeg', ...headers } })
