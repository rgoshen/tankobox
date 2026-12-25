/** What a list of a library is, once asked for: loading, empty, or how many and which. */
import { type ReactNode, useState } from 'react'

import { strings } from '../strings'
import { LoadError } from './LoadError'
import { Loading } from './Page'

interface Props {
  /** Names the search and filter, so that the results of a new one are announced. */
  asked: string
  /** None until the first answer. */
  total: number | undefined
  error: Error | null | undefined
  onRetry: () => void
  count: (total: number) => string
  /** Said where nothing was asked for and nothing is there. */
  none?: string
  filtered: boolean
  onClear: () => void
  children: (total: number) => ReactNode
}

export function Results(props: Props) {
  const { asked, total, error, onRetry, count, filtered, onClear, children } = props
  const { none = strings.browse.none } = props
  // Said once the results of a new search are in, and not when a scan adds to them.
  const [said, setSaid] = useState({ asked, text: '' })
  if (total !== undefined && said.asked !== asked) setSaid({ asked, text: count(total) })
  const [retried, setRetried] = useState(false)
  const retry = () => {
    setRetried(true)
    onRetry()
  }

  return (
    <>
      <p role="status" className="visually-hidden" data-testid="results">
        {said.asked === asked ? said.text : ''}
      </p>
      {total === undefined && !error && <Loading />}
      {total === 0 && !filtered && <p>{none}</p>}
      {total === 0 && filtered && (
        <>
          <p>{strings.browse.noMatch}</p>
          <button type="button" onClick={onClear}>
            {strings.browse.clear}
          </button>
        </>
      )}
      {!!total && (
        <>
          <p className="hint">{count(total)}</p>
          {children(total)}
        </>
      )}
      {/* Last, so that it can stay at the foot of the window. */}
      {error && (
        <LoadError
          error={error}
          onRetry={retry}
          takesFocus={total === undefined}
          retried={retried}
        />
      )}
    </>
  )
}
