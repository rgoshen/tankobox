/** Comics as a table-like list, one line each, or two on a narrow screen. */
import type { CoverItem } from './CoverGrid'
import { type Layout, type Props, VirtualGrid } from './VirtualGrid'

export interface ListItem extends CoverItem {
  pages?: string
}

// Below this, a line's parts go on two. The same width is in styles.css.
const NARROW_REM = 35

function layout(width: number): Layout {
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  return { columns: 1, gap: 0, rowHeight: (width < NARROW_REM * rem ? 5 : 3) * rem }
}

export function ComicList(props: Props<ListItem>) {
  return (
    <VirtualGrid {...props} className="list" layout={layout}>
      {(item) => (
        <span className="line">
          <span className="line-title" title={item.title}>
            {item.title}
          </span>{' '}
          <span className="line-detail">{item.detail}</span>{' '}
          <span className="line-pages">{item.pages}</span>{' '}
          <span className="line-status" title={item.status}>
            {item.status}
          </span>
        </span>
      )}
    </VirtualGrid>
  )
}
