import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, test } from 'vitest'

const css = readFileSync(join(import.meta.dirname, 'theme.css'), 'utf8')

/** The colours of one theme: the dark ones are those inside the media query. */
function tokens(theme: 'light' | 'dark'): Record<string, string> {
  const [light = '', dark = ''] = css.split('@media (prefers-color-scheme: dark)')
  const parse = (block: string) =>
    Object.fromEntries(
      [...block.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})\b/g)].map((m) => [m[1], m[2]]),
    ) as Record<string, string>
  return theme === 'light' ? parse(light) : { ...parse(light), ...parse(dark) }
}

function luminance(colour: string): number {
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((at) => {
    const channel = parseInt(colour.slice(at, at + 2), 16) / 255
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(one: string, other: string): number {
  const [low, high] = [luminance(one), luminance(other)].sort((a, b) => a - b) as [number, number]
  return (high + 0.05) / (low + 0.05)
}

// Text on what it sits on, which needs 4.5:1.
const TEXT = [
  ['ink', 'paper'],
  ['ink', 'surface'],
  ['ink-soft', 'paper'],
  ['ink-soft', 'surface'],
  ['action', 'paper'],
  ['action', 'surface'],
  ['on-action', 'action'],
  ['on-obi', 'obi'],
  ['danger', 'paper'],
  ['danger', 'surface'],
  ['on-danger', 'danger'],
] as const

// Edges of controls and focus rings, which need 3:1.
const SHAPES = [
  ['edge', 'paper'],
  ['edge', 'surface'],
  ['action', 'paper'],
  ['action', 'surface'],
  ['on-obi', 'obi'],
] as const

describe.each(['light', 'dark'] as const)('the %s theme', (theme) => {
  const colours = tokens(theme)
  const ratio = (one: string, other: string) => contrast(colours[one]!, colours[other]!)

  test.each(TEXT)('%s text on %s is readable', (text, ground) => {
    expect(ratio(text, ground)).toBeGreaterThanOrEqual(4.5)
  })

  test.each(SHAPES)('%s stands out from %s', (shape, ground) => {
    expect(ratio(shape, ground)).toBeGreaterThanOrEqual(3)
  })
})

test('the two themes differ', () => {
  expect(tokens('dark').paper).not.toBe(tokens('light').paper)
})

test('the highlighted folder stays visible when the system forces its own colours', () => {
  const styles = readFileSync(join(import.meta.dirname, 'styles.css'), 'utf8')
  const forced = styles.split('@media (forced-colors: active)')[1] ?? ''

  expect(forced).toMatch(/\.folders li\[aria-selected='true'\]\s*{[^}]*background:\s*Highlight;/)
  expect(forced).toMatch(/color:\s*HighlightText;/)
})
