/** Checking a library's new folder, and the switch that moves the library to it. */
import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { api, ApiError } from '../api'
import type { FolderCheck, Library } from '../queries'
import { errorText, strings } from '../strings'
import { Dialog } from './Dialog'
import { FolderPicker } from './FolderPicker'

const text = strings.changeFolder
// How often the check is asked for while the deeper check runs, and only while
// the window is open.
const POLL_MS = 1000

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
  // The library's newest check when the window opened, or the deeper check's:
  // kept while it runs and after, as the design keeps the result with the library.
  const [stored, setStored] = useState<FolderCheck>()
  // Set once the person has chosen a folder or asked for the deeper check, so
  // that the ask on opening never lands over what they have started.
  const touched = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const url = `/api/libraries/${library.id}`

  const check = useMutation({
    mutationFn: (path: string) =>
      api<FolderCheck>(`${url}/folder-check`, { method: 'POST', json: { path } }),
    onSuccess: (answered) => {
      touched.current = true
      setStored(undefined)
      setStart(answered.path)
    },
  })

  const look = useMutation({
    mutationFn: (checkId: number) =>
      api<FolderCheck>(`${url}/folder-check/look-inside`, {
        method: 'POST',
        json: { check_id: checkId },
      }),
    onSuccess: (answered) => {
      touched.current = true
      check.reset()
      setStored(answered)
    },
    onError: (error) => setNote(errorText(error)),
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

  // The newest check of the library, whether it came from a check just made, a
  // deeper check asked for, or the window opening.
  const result = stored ?? check.data

  // The window opens at the result when the library's check is under way or done,
  // and at the picker otherwise. The picker is there if the ask cannot be made.
  useEffect(() => {
    let live = true
    api<FolderCheck | null>(`${url}/folder-check`)
      .then((newest) => {
        if (!live || touched.current || newest === null) return
        if (newest.looking === 'running' || newest.looking === 'done') {
          setStored(newest)
          setStart(newest.path)
        }
      })
      .catch(() => {
        // Nothing to open at: the picker is shown.
      })
    return () => {
      live = false
    }
  }, [url])

  // While the deeper check runs, the check is asked for each second — and only
  // while the window is open, as the timer goes with it.
  const running = result?.looking === 'running'
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => {
      api<FolderCheck | null>(`${url}/folder-check`)
        .then((newest) => setStored(newest ?? undefined))
        .catch(() => {
          // The next ask tries again; the last numbers stay.
        })
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [running, url])

  const resultId = result?.id
  const resultLooking = result?.looking
  useEffect(() => {
    if (
      resultId !== undefined &&
      resultLooking !== undefined &&
      resultLooking !== 'running' &&
      !check.isPending
    ) {
      heading.current?.focus()
    }
  }, [resultId, resultLooking, check.isPending])

  const where = (path: string) =>
    path ? <bdi className="path">{path}</bdi> : strings.library.wholeFolder

  const choose = (path: string) => {
    touched.current = true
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
          {!check.isPending && !check.isError && running && (
            <>
              {/* Said once, at the start: the numbers of where it has got are
                  shown but not announced, for each file would be each second. */}
              <p role="status">{text.lookingInside}</p>
              <p>{text.lookingProgress(result?.looked_at ?? 0, result?.to_look_at ?? 0)}</p>
              <p>{text.canTakeAWhile}</p>
              <div className="actions">
                <button type="button" onClick={close}>
                  {text.cancel}
                </button>
              </div>
            </>
          )}
          {!check.isPending && !check.isError && !running && result !== undefined && (
            <>
              {note !== undefined && (
                <p className="error" role="alert">
                  {note}
                </p>
              )}
              <h3 ref={heading} tabIndex={-1}>
                {result.total === 0
                  ? text.noComics
                  : result.usable
                    ? text.found(result.found, result.total)
                    : result.looking === 'done' && result.found === 0
                      ? text.noneFoundAlsoByPages
                      : text.noneFound}
              </h3>
              {result.looking === 'failed' && <p>{text.lookFailed}</p>}
              <p>
                {text.now} {where(library.path)}
              </p>
              <p>
                {text.new} {where(result.path)}
              </p>
              {result.usable && result.missing > 0 && (
                <p>{text.notFound(result.missing)}</p>
              )}
              {result.usable && result.new_files > 0 && (
                <p>{text.newFiles(result.new_files)}</p>
              )}
              <div className="actions">
                {result.usable && (
                  <button
                    type="button"
                    className="primary"
                    aria-disabled={switching.isPending}
                    onClick={() => {
                      const chosen = result
                      if (chosen === undefined || switching.isPending) return
                      switching.mutate(chosen.id, { onSuccess: close })
                    }}
                  >
                    {text.use}
                  </button>
                )}
                {result.missing > 0 &&
                  (result.looking === 'no' || result.looking === 'failed') && (
                    <button
                      type="button"
                      aria-disabled={look.isPending}
                      onClick={() => {
                        if (look.isPending) return
                        const asked = result
                        if (asked === undefined) return
                        look.mutate(asked.id)
                      }}
                    >
                      {text.lookInside}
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
                    setStored(undefined)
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
          {!check.isPending && !check.isError && !running && result === undefined && (
            <>
              <FolderPicker start={start} onChoose={choose} />
              <div className="actions">
                <button type="button" onClick={close}>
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