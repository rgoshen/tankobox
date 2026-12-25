/** How far a comic has been read, as an icon in the corner of its cover. The three differ in
 * shape, so that nothing rests on colour. */
import type { Schemas } from '../queries'

export interface Badge {
  status: Schemas['Status']
  /** The same in words, for its tooltip and for a screen reader. */
  words: string
  /** How many times a comic that is read has been finished; none where that isn't known. */
  count?: number
  /** How much of the comic is behind a reader, from 0 to 1. */
  part?: number
  /** Unset where the words are not already to be read under the cover. */
  quiet?: boolean
}

// A ring that is all but full or empty would look like one of the other two.
const LEAST = 0.1
const MOST = 0.9

function Icon({ status, part = 0.5 }: Badge) {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      {status === 'read' ? (
        <path d="M2.5 8.5l3.5 3.5 7.5-8" />
      ) : status === 'in_progress' ? (
        <>
          <circle className="track" cx="8" cy="8" r="6" />
          <circle
            className="arc"
            cx="8"
            cy="8"
            r="6"
            pathLength="100"
            strokeDasharray={`${Math.max(LEAST, Math.min(part, MOST)) * 100} 100`}
            transform="rotate(-90 8 8)"
          />
        </>
      ) : (
        <circle className="dot" cx="8" cy="8" r="5" />
      )}
    </svg>
  )
}

export function StatusBadge(badge: Badge) {
  const { status, words, count, quiet } = badge
  return (
    // Where the words are under the cover, they are heard there and not here as well.
    <span className="badge" data-status={status} title={words} aria-hidden={quiet || undefined}>
      <Icon {...badge} />
      {!!count && <span aria-hidden="true">{count}</span>}
      {!quiet && <span className="visually-hidden">{words}</span>}
    </span>
  )
}
