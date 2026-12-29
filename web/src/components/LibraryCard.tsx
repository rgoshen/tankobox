/** One library, drawn as a volume: its spine is on the side a book of its kind has it. */
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { type FormEvent, type RefObject, useId, useRef, useState } from 'react'

import { api, ApiError } from '../api'
import { isUnfinished, type Job, librariesQuery, type Library, scansQuery } from '../queries'
import { errorText, strings } from '../strings'
import { ChangeFolderDialog } from './ChangeFolderDialog'
import { Dialog } from './Dialog'
import { Field } from './Field'
import { JobStatus } from './JobStatus'
import { TypeChoice } from './TypeChoice'

const text = strings.library

/** Whether a failed request is known to have changed nothing: the server said no. */
function changedNothing(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  return error.code === 'database_busy' || (error.status >= 400 && error.status < 500)
}

interface Props {
  library: Library
  /** Its running scan, or else its newest. */
  job: Job | undefined
  onRemoved: () => void
}

export function LibraryCard({ library, job, onRemoved }: Props) {
  const queryClient = useQueryClient()
  const [dialog, setDialog] = useState<'edit' | 'remove' | 'folder'>()
  // Where the folder window was opened from: Edit's button is gone afterwards, the
  // card's is not, and the browser puts the focus back to what is still there.
  const [folderFrom, setFolderFrom] = useState<'edit' | 'card'>()
  // The scan the switch queued, announced even when it ends at once.
  const [switchAsked, setSwitchAsked] = useState(0)
  const id = useId()
  const title = useRef<HTMLHeadingElement>(null)
  // For a button that is about to go: the focus would otherwise fall to the top of the page.
  const keepFocus = () => title.current?.focus()
  // A changed type needs a scan, which is owed until one has been asked for successfully.
  const scanOwedRef = useRef(false)
  const url = `/api/libraries/${library.id}`
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: scansQuery.queryKey })
    void queryClient.invalidateQueries({ queryKey: librariesQuery.queryKey })
  }
  // Each request carries the id of the scan then on the card, so that its error is shown only
  // until the next one.
  const start = (action: 'scan' | 'confirm-missing') =>
    api<{ job_id: number }>(`${url}/${action}`, { method: 'POST' })
  type Started = { job_id: number }
  const scan = useMutation<Started, Error, number | undefined>({
    mutationFn: () => start('scan'),
    onSuccess: () => {
      scanOwedRef.current = false
      refresh()
    },
  })
  const confirm = useMutation<Started, Error, number | undefined>({
    mutationFn: () => start('confirm-missing'),
    onSettled: refresh,
  })
  const scanning = job !== undefined && isUnfinished(job)
  const problem = [scan, confirm].find((asked) => asked.isError && asked.variables === job?.id)?.error

  // The newest scan this page asked for, which is announced even if it ends at once.
  const asked = Math.max(scan.data?.job_id ?? 0, confirm.data?.job_id ?? 0, switchAsked)

  return (
    <article className={`volume ${library.type}`} aria-labelledby={id}>
      <h2 id={id} ref={title} tabIndex={-1}>
        <bdi>{library.name}</bdi>
      </h2>
      <p>
        {text.comics(library.comic_count)} {text.in}{' '}
        {library.path ? <bdi className="path">{library.path}</bdi> : text.wholeFolder}
      </p>
      <p className="hint">{text.type[library.type]}</p>

      {library.status === 'offline' && (
        <div className="obi">
          <p>{text.offline}</p>
          <div className="answer">
            <button
              type="button"
              onClick={() => {
                setFolderFrom('card')
                setDialog('folder')
              }}
            >
              {text.folderMoved}
            </button>
          </div>
        </div>
      )}

      {library.pending_missing > 0 && (
        <div className="obi">
          <p>
            <strong>{text.gone(library.pending_missing)}</strong>
          </p>
          <div className="answer">
            <button
              type="button"
              aria-describedby={`${id}-mark`}
              aria-disabled={confirm.isPending}
              onClick={() => {
                if (!confirm.isPending) confirm.mutate(job?.id, { onSuccess: keepFocus })
              }}
            >
              {text.markMissing}
            </button>
            <p id={`${id}-mark`}>{text.markMissingHint}</p>
          </div>
          <div className="answer">
            <button
              type="button"
              aria-describedby={`${id}-check`}
              aria-disabled={scan.isPending || scanning}
              onClick={() => {
                if (!scan.isPending && !scanning) scan.mutate(job?.id, { onSuccess: keepFocus })
              }}
            >
              {text.checkAgain}
            </button>
            <p id={`${id}-check`}>{text.checkAgainHint}</p>
          </div>
        </div>
      )}

      {!library.writable && (
        <p className="read-only">
          {text.readOnly} {library.writable_reason}
        </p>
      )}

      <JobStatus library={library} job={job} asked={asked} onCancel={keepFocus} />

      {problem && (
        <p className="error" role="alert">
          {errorText(problem)}
        </p>
      )}

      <div className="actions">
        {library.comic_count > 0 && (
          <Link
            to="/libraries/$libraryId"
            params={{ libraryId: String(library.id) }}
            className="button"
            aria-describedby={id}
          >
            {text.browse}
          </Link>
        )}
        <button
          type="button"
          aria-disabled={scan.isPending || scanning}
          onClick={() => {
            if (!scan.isPending && !scanning) scan.mutate(job?.id)
          }}
        >
          {text.scanNow}
        </button>
        <button type="button" onClick={() => setDialog('edit')}>
          {text.edit}
        </button>
        <button type="button" onClick={() => setDialog('remove')}>
          {text.remove}
        </button>
      </div>

      {dialog === 'edit' && (
        <EditDialog
          library={library}
          scanOwedRef={scanOwedRef}
          onClose={() => setDialog(undefined)}
          onSaved={refresh}
          onChangeFolder={() => {
            setFolderFrom('edit')
            setDialog('folder')
          }}
        />
      )}
      {dialog === 'folder' && (
        <ChangeFolderDialog
          library={library}
          onClose={() => {
            setDialog(undefined)
            setFolderFrom(undefined)
            if (folderFrom === 'edit') keepFocus()
          }}
          onChanged={(jobId) => {
            setSwitchAsked(jobId)
            refresh()
            keepFocus()
          }}
        />
      )}
      {dialog === 'remove' && (
        <RemoveDialog library={library} onClose={() => setDialog(undefined)} onRemoved={onRemoved} />
      )}
    </article>
  )
}

interface EditProps {
  library: Library
  scanOwedRef: RefObject<boolean>
  onClose: () => void
  onSaved: () => void
  /** Closes Edit without saving, and opens the folder change in its place. */
  onChangeFolder: () => void
}

function EditDialog({ library, scanOwedRef, onClose, onSaved, onChangeFolder }: EditProps) {
  const [name, setName] = useState(library.name)
  const [type, setType] = useState(library.type)
  const [unnamed, setUnnamed] = useState(false)
  const nameField = useRef<HTMLInputElement>(null)
  const url = `/api/libraries/${library.id}`
  const save = useMutation({
    mutationFn: async () => {
      // Names are read differently for the other type, which takes a scan. It is owed before
      // the change is sent, as the change can be made and its answer lost.
      const owedBefore = scanOwedRef.current
      if (type !== library.type) scanOwedRef.current = true
      try {
        await api(url, { method: 'PATCH', json: { name, type } })
      } catch (error) {
        if (changedNothing(error)) scanOwedRef.current = owedBefore
        throw error
      }
      if (scanOwedRef.current) {
        await api(`${url}/scan`, { method: 'POST' })
        scanOwedRef.current = false
      }
    },
    onSettled: onSaved,
  })

  return (
    <Dialog title={text.editTitle(library.name)} onClose={onClose}>
      {(close) => (
        <form
          noValidate
          onSubmit={(event: FormEvent) => {
            event.preventDefault()
            if (save.isPending) return
            setUnnamed(!name.trim())
            if (name.trim()) save.mutate(undefined, { onSuccess: close })
            else nameField.current?.focus()
          }}
        >
          <p className="hint">{strings.allRequired}</p>
          <Field
            ref={nameField}
            name="name"
            required
            label={strings.add.name}
            value={name}
            maxLength={100}
            error={unnamed && !name.trim() ? strings.add.missingName : undefined}
            onChange={(event) => setName(event.target.value)}
          />
          <TypeChoice value={type} onChange={setType} />
          <p className="hint">{text.typeChange}</p>
          {save.isError && (
            <p className="error" role="alert">
              {errorText(save.error)}
            </p>
          )}
          <div className="actions">
            <button type="submit" className="primary" aria-disabled={save.isPending}>
              {text.save}
            </button>
            <button type="button" onClick={close}>
              {text.cancel}
            </button>
            <button type="button" onClick={onChangeFolder}>
              {text.changeFolder}
            </button>
          </div>
        </form>
      )}
    </Dialog>
  )
}

interface RemoveProps {
  library: Library
  onClose: () => void
  onRemoved: () => void
}

function RemoveDialog({ library, onClose, onRemoved }: RemoveProps) {
  const queryClient = useQueryClient()
  const remove = useMutation({
    mutationFn: () => api(`/api/libraries/${library.id}`, { method: 'DELETE' }),
  })

  return (
    <Dialog title={text.removeTitle(library.name)} onClose={onClose}>
      {(close) => (
        <>
          <p>{text.removeWarning}</p>
          {remove.isError && (
            <p className="error" role="alert">
              {errorText(remove.error)}
            </p>
          )}
          <div className="actions">
            {/* First, so that it is what has the focus when the dialog opens. */}
            <button type="button" onClick={close}>
              {text.keep}
            </button>
            <button
              type="button"
              className="danger"
              aria-disabled={remove.isPending}
              onClick={() => {
                if (remove.isPending) return
                remove.mutate(undefined, {
                  onSuccess: () => {
                    close()
                    // Before the card goes, while this page still has something to focus.
                    onRemoved()
                    void queryClient.invalidateQueries({ queryKey: librariesQuery.queryKey })
                  },
                })
              }}
            >
              {text.removeConfirm}
            </button>
          </div>
        </>
      )}
    </Dialog>
  )
}
