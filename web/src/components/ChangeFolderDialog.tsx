/** Checking a library's new folder, and the switch that moves the library to it. */
import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { api, ApiError } from '../api'
import type { FolderCheck, Library } from '../queries'
import { errorText, strings } from '../strings'
import { Dialog } from './Dialog'
import { FolderPicker } from './FolderPicker'

const text = strings.changeFolder

interface Props {
  library: Library
  onClose: () => void
  /** The scan the switch queued, once it has settled however it ended. */
  onChanged: (scanJobId: number) => void
}

export function ChangeFolderDialog({ library, onClose, onChanged }: Props) {
  // Where the picker opens: the top at first, and the folder just checked after.
  const [start, setStart] = useState('')
  // The server's word about a refused switch, kept above the numbers it explains.
  const [note, setNote] = useState<string>()
  const heading = useRef<HTMLHeadingElement>(null)
  const url = `/api/libraries/${library.id}`

  const check = useMutation({
    mutationFn: (path: string) =>
      api<FolderCheck>(`${url}/folder-check`, { method: 'POST', json: { path } }),
    onSuccess: (result) => setStart(result.path),
  })

  const switching = useMutation({
    mutationFn: (checkId: number) =>
      api<{ job_id: number }>(`${url}/folder`, { method: 'PUT', json: { check_id: checkId } }),
    // The card hears of the switch from here, so a closed window or a reset does
    // not skip the refresh, however late the answer lands.
    onSettled: (result) => {
      if (result !== undefined) onChanged(result.job_id)
    },
    onError: (error) => {
      setNote(errorText(error))
      if (error instanceof ApiError && error.code === 'check_outdated') {
        // The check is made again by itself; its message stays above the new numbers.
        check.mutate(start)
      }
    },
  })

  useEffect(() => {
    if (check.data !== undefined && !check.isPending) heading.current?.focus()
  }, [check.data, check.isPending])

  const where = (path: string) =>
    path ? <bdi className="path">{path}</bdi> : strings.library.wholeFolder

  const choose = (path: string) => {
    setNote(undefined)
    setStart(path)
    check.mutate(path)
  }

  return (
    <Dialog title={text.title(library.name)} onClose={onClose}>
      {(close) => (
        <>
          {check.isPending && (
            <>
              <p role="status">{text.checking}</p>
              <div className="actions">
                <button type="button" onClick={close}>
                  {text.cancel}
                </button>
              </div>
            </>
          )}
          {check.isError && (
            <>
              {note !== undefined && (
                <p className="error" role="alert">
                  {note}
                </p>
              )}
              <p className="error" role="alert">
                {errorText(check.error)}
              </p>
              <FolderPicker start={start} onChoose={choose} />
              <div className="actions">
                <button type="button" onClick={close}>
                  {text.cancel}
                </button>
              </div>
            </>
          )}
          {!check.isPending && !check.isError && check.data === undefined && (
            <>
              <FolderPicker start={start} onChoose={choose} />
              <div className="actions">
                <button type="button" onClick={close}>
                  {text.cancel}
                </button>
              </div>
            </>
          )}
          {check.data !== undefined && !check.isPending && !check.isError && (
            <>
              {note !== undefined && (
                <p className="error" role="alert">
                  {note}
                </p>
              )}
              <h3 ref={heading} tabIndex={-1}>
                {check.data.total === 0
                  ? text.noComics
                  : check.data.usable
                    ? text.found(check.data.found, check.data.total)
                    : text.noneFound}
              </h3>
              <p>
                {text.now} {where(library.path)}
              </p>
              <p>
                {text.new} {where(check.data.path)}
              </p>
              {check.data.usable && check.data.missing > 0 && (
                <p>{text.notFound(check.data.missing)}</p>
              )}
              {check.data.usable && check.data.new_files > 0 && (
                <p>{text.newFiles(check.data.new_files)}</p>
              )}
              <div className="actions">
                {check.data.usable && (
                  <button
                    type="button"
                    className="primary"
                    aria-disabled={switching.isPending}
                    onClick={() => {
                      const result = check.data
                      if (result === undefined || switching.isPending) return
                      switching.mutate(result.id, { onSuccess: close })
                    }}
                  >
                    {text.use}
                  </button>
                )}
                <button
                  type="button"
                  aria-disabled={switching.isPending}
                  onClick={() => {
                    if (switching.isPending) return
                    setNote(undefined)
                    check.reset()
                    switching.reset()
                  }}
                >
                  {text.chooseAnother}
                </button>
                <button
                  type="button"
                  aria-disabled={switching.isPending}
                  onClick={() => {
                    if (!switching.isPending) close()
                  }}
                >
                  {text.cancel}
                </button>
              </div>
            </>
          )}
        </>
      )}
    </Dialog>
  )
}
