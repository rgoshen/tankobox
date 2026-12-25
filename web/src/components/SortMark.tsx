/** Says which way a column is sorted: two outlined triangles where it isn't, or the one solid
 * triangle of its way. Drawn, so that it is the same everywhere, and each form takes the same
 * room. The header says it in words to a screen reader. */
import type { Order } from '../browsing'

const TRIANGLES: { order: Order; way: 'up' | 'down'; points: string }[] = [
  { order: 'asc', way: 'up', points: '5,1.5 9,6.5 1,6.5' },
  { order: 'desc', way: 'down', points: '1,9.5 9,9.5 5,14.5' },
]

export function SortMark({ order }: { order?: Order }) {
  return (
    <svg className="sort-mark" viewBox="0 0 10 16" aria-hidden="true" focusable="false">
      {TRIANGLES.filter((triangle) => !order || triangle.order === order).map((triangle) => (
        <polygon
          key={triangle.way}
          data-way={triangle.way}
          className={order ? 'solid' : 'outline'}
          points={triangle.points}
        />
      ))}
    </svg>
  )
}
