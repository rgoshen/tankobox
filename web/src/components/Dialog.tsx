import { type ReactNode, useEffect, useId, useState } from 'react'

interface Props {
  title: string
  onClose: () => void
  /** Closes the dialog through the browser, which puts focus back where it was. */
  children: (close: () => void) => ReactNode
  /** Starts at the title, for one that is read: the browser would go to the first control. */
  atTitle?: boolean
}

/** A modal dialog. The browser keeps focus inside it and closes it on Escape. */
export function Dialog({ title, onClose, children, atTitle = false }: Props) {
  const [dialog, setDialog] = useState<HTMLDialogElement | null>(null)
  const id = useId()
  useEffect(() => {
    if (!dialog || dialog.open) return
    dialog.showModal()
    if (atTitle) dialog.querySelector('h2')!.focus()
  }, [dialog, atTitle])
  return (
    <dialog ref={setDialog} aria-labelledby={id} onClose={onClose}>
      <h2 id={id} tabIndex={atTitle ? -1 : undefined}>
        {title}
      </h2>
      {children(() => dialog?.close())}
    </dialog>
  )
}
