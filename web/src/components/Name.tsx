/** A name in a series. Where there is too little room the name is cut, and not the volume and
 * number after it, which tell one comic of a series from the next. Only numbers too long to
 * leave the start of the name are cut too. */
export function Name({ text, numbering }: { text?: string; numbering?: string }) {
  if (!text || !numbering || !text.endsWith(` ${numbering}`)) return text
  const name = text.slice(0, -numbering.length - 1)
  return (
    <span className="name">
      <span className="name-start">
        {/* By its own script, so that either way it is the end that is cut. */}
        <span className="name-cut" dir="auto">
          {name}
        </span>
      </span>{' '}
      <span className="name-keep">{numbering}</span>
    </span>
  )
}
