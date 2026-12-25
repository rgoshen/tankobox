/** A search box whose words are used once typing pauses, or on Enter.
 *
 * Japanese and others are typed by composing: what is in the box meanwhile is not yet what the
 * person means, so nothing is searched for, or put in its place, until that ends.
 */
import { type FormEvent, type Ref, useEffect, useId, useState } from 'react'

import { strings } from '../strings'

const PAUSE_MS = 250

interface Props {
  /** What is being searched for now. */
  value: string
  /** Must not change between renders, or the pause starts again. */
  onSearch: (words: string) => void
  ref?: Ref<HTMLInputElement>
}

export function SearchBox({ value, onSearch, ref }: Props) {
  const id = useId()
  const [text, setText] = useState(value)
  const [known, setKnown] = useState(value)
  const [composing, setComposing] = useState(false)
  // Changed from outside, as by going back: show that, unless it is what was typed.
  if (value !== known) {
    setKnown(value)
    if (!composing && value !== text.trim()) setText(value)
  }

  useEffect(() => {
    if (composing || text.trim() === value) return
    const timer = setTimeout(() => onSearch(text.trim()), PAUSE_MS)
    return () => clearTimeout(timer)
  }, [text, value, composing, onSearch])

  return (
    <form
      role="search"
      className="search field"
      onSubmit={(event: FormEvent) => {
        event.preventDefault()
        if (!composing) onSearch(text.trim())
      }}
    >
      <label htmlFor={id}>{strings.browse.search}</label>
      <input
        ref={ref}
        id={id}
        type="search"
        name="q"
        maxLength={200}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onCompositionStart={() => setComposing(true)}
        onCompositionEnd={() => setComposing(false)}
      />
    </form>
  )
}
