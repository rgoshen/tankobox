/** Says which way a column is sorted: two outlined triangles where it isn't, or the one solid
 * triangle of its way. Drawn, so that it is the same everywhere, and each form takes the same
 * room. Beside it is the sort's place among several. The header says both in words to a screen
 * reader. */
import type { Order } from '../browsing'

// Outlined, the two are a pair, one over the other. Alone and solid, a triangle is larger and
// in the middle: a small one in the lower half would look like an underscore.
const TRIANGLES: { order: Order; way: 'up' | 'down'; pair: string; alone: string }[] = [
  { order: 'asc', way: 'up', pair: '5,1.5 9,6.5 1,6.5', alone: '5,5.2 9.3,10.8 0.7,10.8' },
  { order: 'desc', way: 'down', pair: '1,9.5 9,9.5 5,14.5', alone: '0.7,5.2 9.3,5.2 5,10.8' },
]

interface Props {
  order?: Order
  place?: number
  /** Whether there is room for a place number, with one or without. */
  roomy: boolean
}

export function SortMark({ order, place, roomy }: Props) {
  return (
    <>
      <svg className="sort-mark" viewBox="0 0 10 16" aria-hidden="true" focusable="false">
        {TRIANGLES.filter((triangle) => !order || triangle.order === order).map((triangle) => (
          <polygon
            key={triangle.way}
            data-way={triangle.way}
            className={order ? 'solid' : 'outline'}
            points={order ? triangle.alone : triangle.pair}
          />
        ))}
      </svg>
      {/* Its room is kept where there is no number, so that nothing moves as one comes, but
          not in a narrow header, whose words need it more. */}
      {roomy && (
        <span className="sort-place" aria-hidden="true">
          {place}
        </span>
      )}
    </>
  )
}
