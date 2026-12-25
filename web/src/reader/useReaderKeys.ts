/** The keys of the reader. The browser keeps its own: anything with Ctrl, Cmd or Alt. */
import { useEffect } from 'react'

export type Action =
  | 'left'
  | 'right'
  | 'up'
  | 'down'
  | 'forward'
  | 'back'
  | 'first'
  | 'last'
  | 'fullscreen'
  | 'escape'

const ACTIONS: Record<string, Action> = {
  ArrowLeft: 'left',
  ArrowRight: 'right',
  ArrowUp: 'up',
  ArrowDown: 'down',
  ' ': 'forward',
  PageDown: 'forward',
  PageUp: 'back',
  Home: 'first',
  End: 'last',
  Escape: 'escape',
  f: 'fullscreen',
  F: 'fullscreen',
}

export function actionOf(event: KeyboardEvent): Action | undefined {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return
  const at = event.target instanceof Element ? event.target : document.body
  // A field, a list to choose from and an open dialog need the keys for themselves.
  if (at.closest('input, select, textarea, dialog, [contenteditable="true"]')) return
  // These work the button or link that has the focus.
  if ((event.key === ' ' || event.key === 'Enter') && at.closest('button, a')) return
  if (event.key === ' ' && event.shiftKey) return 'back'
  return ACTIONS[event.key]
}

/** ``act`` says whether it did anything, and if not the browser does what it would have. */
export function useReaderKeys(act: (action: Action) => boolean): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const action = actionOf(event)
      if (action && act(action)) event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
}
