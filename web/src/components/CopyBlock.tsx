/** A command or a snippet to take elsewhere: all of it in view, with a button that copies it. */
import { useEffect, useRef, useState } from 'react'

import { strings } from '../strings'

const words = strings.copy

/** How long the button shows that it has copied. */
const SHOWN_MS = 2000

/**
 * The older way to copy, for where there is no clipboard: a page not served over HTTPS or from
 * this computer. True only if the browser asked for what to copy. If not, the text stays selected.
 */
function copySelected(element: HTMLElement, text: string): boolean {
  const selection = getSelection()
  selection?.selectAllChildren(element)
  let asked = false
  const give = (event: ClipboardEvent) => {
    event.clipboardData?.setData('text/plain', text)
    event.preventDefault()
    asked = true
  }
  document.addEventListener('copy', give)
  let done = false
  try {
    // Deprecated, and there is nothing else for plain HTTP.
    done = document.execCommand('copy') && asked
  } catch {
    // No such command.
  }
  document.removeEventListener('copy', give)
  if (done) selection?.removeAllRanges()
  return done
}

interface Props {
  text: string
  /** The button's name, which says what it copies. */
  label: string
}

export function CopyBlock({ text, label }: Props) {
  const [result, setResult] = useState<{ copied: boolean; said: string }>()
  const last = useRef('')
  const code = useRef<HTMLElement>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])

  const copy = async () => {
    clearTimeout(timer.current)
    setResult(undefined)
    // Undefined where the browser offers none, whatever the type says.
    const clipboard = navigator.clipboard as Clipboard | undefined
    let copied = false
    if (clipboard) {
      copied = await clipboard.writeText(text).then(
        () => true,
        () => false,
      )
    }
    if (!copied && code.current) copied = copySelected(code.current, text)
    const message = copied ? words.done : words.select
    // A screen reader may pass over the same words twice, so a repeat differs by a space
    // that is not seen.
    last.current = last.current === message ? `${message}\u00a0` : message
    setResult({ copied, said: last.current })
    if (copied) timer.current = setTimeout(() => setResult(undefined), SHOWN_MS)
  }

  return (
    <div className="command">
      <div className="command-box">
        <pre>
          <code ref={code}>{text}</code>
        </pre>
        <button
          type="button"
          aria-label={label}
          title={label}
          onClick={() => void copy()}
        >
          <svg
            data-icon={result?.copied ? 'done' : 'copy'}
            aria-hidden="true"
            viewBox="0 0 24 24"
            width="20"
            height="20"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            {result?.copied ? (
              <path d="M4 12.5l5 5L20 6.5" />
            ) : (
              <>
                <rect x="9" y="9" width="11" height="11" rx="2" />
                <path d="M5 15V6a2 2 0 0 1 2-2h9" />
              </>
            )}
          </svg>
        </button>
      </div>
      <p role="status" className={result && !result.copied ? 'hint' : 'visually-hidden'}>
        {result?.said}
      </p>
    </div>
  )
}
