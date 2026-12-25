import { type Ref, useId } from 'react'

import type { Schemas } from '../queries'
import { strings } from '../strings'

type LibraryType = Schemas['LibraryType']

interface Props {
  value: LibraryType
  onChange: (type: LibraryType) => void
  /** The chosen radio, to move focus to. */
  ref?: Ref<HTMLInputElement>
}

/** Comics or manga, with what the choice changes beside each. */
export function TypeChoice({ value, onChange, ref }: Props) {
  const id = useId()
  return (
    <fieldset>
      <legend>{strings.type.legend}</legend>
      {(['comics', 'manga'] as const).map((type) => (
        <div className="choice-row" key={type}>
          <input
            ref={value === type ? ref : undefined}
            type="radio"
            id={`${id}-${type}`}
            name={id}
            checked={value === type}
            onChange={() => onChange(type)}
            aria-describedby={`${id}-${type}-hint`}
          />
          <label htmlFor={`${id}-${type}`}>{strings.type[type]}</label>
          <p className="hint" id={`${id}-${type}-hint`}>
            {strings.type.hints[type]}
          </p>
        </div>
      ))}
    </fieldset>
  )
}
