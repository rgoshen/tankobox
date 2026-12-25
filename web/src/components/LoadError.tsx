/** Part of a list that could not be fetched, said where it can be seen however far down. */
import { useEffect, useRef } from 'react'

import { errorText, strings } from '../strings'

interface Props {
  error: Error
  onRetry: () => void
  /** Set where there is no list, to take a focus that went with it. */
  takesFocus?: boolean
  /** Whether it was tried again already, which leaves the focus on the page's heading. */
  retried?: boolean
}

export function LoadError({ error, onRetry, takesFocus, retried }: Props) {
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const focused = document.activeElement
    const lost = focused === document.body || (retried && !!focused?.matches('main h1'))
    if (takesFocus && lost) button.current!.focus({ preventScroll: true })
    // Once for each failure, and not when the person has since moved on. A quick one can follow
    // another with nothing drawn between them, so this need not appear anew.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [error])
  const retry = () => {
    // This goes while the page is fetched, so the focus is put back in the list first.
    const to = document.querySelector<HTMLElement>('.virtual a[tabindex="0"]')
    const heading = document.querySelector<HTMLElement>('main h1')
    ;(to ?? heading)?.focus({ preventScroll: true })
    onRetry()
  }
  return (
    <div className="load-error">
      <p className="error" role="alert">
        {errorText(error)}
      </p>
      <button ref={button} type="button" onClick={retry}>
        {strings.browse.tryAgain}
      </button>
    </div>
  )
}
