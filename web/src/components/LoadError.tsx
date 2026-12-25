/** Part of a list that could not be fetched, said where it can be seen however far down. */
import { errorText, strings } from '../strings'

interface Props {
  error: Error
  onRetry: () => void
}

export function LoadError({ error, onRetry }: Props) {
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
      <button type="button" onClick={retry}>
        {strings.browse.tryAgain}
      </button>
    </div>
  )
}
