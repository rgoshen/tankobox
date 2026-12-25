import { type ReactNode, useEffect, useId, useState } from 'react'

interface Props {
  title: string
  onClose: () => void
  /** Closes the dialog through the browser, which puts focus back where it was. */
  children: (close: () => void) => ReactNode
}

/** A modal dialog. The browser keeps focus inside it and closes it on Escape. */
export function Dialog({ title, onClose, children }: Props) {
  const [dialog, setDialog] = useState<HTMLDialogElement | null>(null)
  const id = useId()
  useEffect(() => {
    if (dialog && !dialog.open) dialog.showModal()
  }, [dialog])
  return (
    <dialog ref={setDialog} aria-labelledby={id} onClose={onClose}>
      <h2 id={id}>{title}</h2>
      {children(() => dialog?.close())}
    </dialog>
  )
}
