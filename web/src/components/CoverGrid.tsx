/** Comics, or series, as a wall of covers. */
import { Cover } from './Cover'
import { Name } from './Name'
import { type Badge, StatusBadge } from './StatusBadge'
import { type Layout, type Props, VirtualGrid } from './VirtualGrid'

export interface CoverItem {
  href: string
  title: string
  /** None for one that has no cover yet. */
  cover: string | null
  /** A line under the title. */
  detail?: string
  /** The volume and number that end `title`, `detail` or a column, never to be cut off. */
  numbering?: string
  /** What the person should know about it, such as that it is missing. */
  status?: string
  /** The status says what is wrong with it, and needs the detail's line too. */
  problem?: boolean
  /** Unset where no cover will come later. */
  retry?: boolean
  /** A series has none. */
  badge?: Badge
}

const NARROWEST = 150
const GAP = 12
// The room for the title and the lines under it, in the person's text size.
const CAPTION_REM = 4.75

function layout(width: number): Layout {
  const columns = Math.max(1, Math.floor((width + GAP) / (NARROWEST + GAP)))
  const cell = (width - GAP * (columns - 1)) / columns
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  return { columns, gap: GAP, rowHeight: Math.round(cell * 1.5 + CAPTION_REM * rem + GAP) }
}

export function CoverGrid(props: Props<CoverItem>) {
  return (
    <VirtualGrid {...props} className="covers" layout={layout}>
      {(item, onScreen, near) => (
        <>
          <Cover
            // A comic that comes back is asked about afresh.
            key={`${item.cover} ${item.retry}`}
            src={item.cover}
            title={item.title}
            onScreen={onScreen}
            near={near}
            retry={item.retry}
          />
          <span className="cell-title" title={item.title}>
            {/* Under a title of its own is its place; without one, the title is the place. */}
            <Name text={item.title} numbering={item.detail ? undefined : item.numbering} />
          </span>{' '}
          {!item.problem && item.detail && (
            <span className="cell-detail" title={item.detail}>
              <Name text={item.detail} numbering={item.numbering} />
            </span>
          )}{' '}
          {item.status && (
            <span className={item.problem ? 'cell-status problem' : 'cell-status'}>
              {item.status}
            </span>
          )}{' '}
          {/* Drawn over the cover's corner, and read out after what is under it. */}
          {item.badge && <StatusBadge {...item.badge} />}
        </>
      )}
    </VirtualGrid>
  )
}
