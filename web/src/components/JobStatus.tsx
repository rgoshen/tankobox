/** How a library's newest scan is going, or how it went. */
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'

import { api } from '../api'
import { isUnfinished, type Job, type Library } from '../queries'
import { errorText, strings } from '../strings'

const text = strings.scan

/** What a screen reader hears. It changes at the start, each quarter and the end, so that it
 * does not talk over everything while a long scan counts up. */
function announcement(job: Job, name: string): string {
  if (job.state === 'queued' || job.state === 'waiting') return text.sayWaiting(name)
  if (job.state !== 'running') return text.sayEnded[job.state](name)
  if (!job.total) return text.sayStarted(name)
  return text.sayPercent(name, Math.floor((job.done / job.total) * 4) * 25)
}

interface Props {
  library: Library
  job: Job | undefined
  /** The scan this page asked for, which is announced even if it ends at once. */
  asked: number | undefined
  /** The cancel button goes with the scan. */
  onCancel: () => void
}

export function JobStatus({ library, job, asked, onCancel }: Props) {
  // A scan that was over before the page opened is shown, but not announced.
  const [watched, setWatched] = useState<number>()
  const running = job !== undefined && isUnfinished(job)
  if (running && watched !== job.id) setWatched(job.id)

  const cancel = useMutation({
    mutationFn: (id: number) => api(`/api/jobs/${id}/cancel`, { method: 'POST' }),
  })
  const spoken = job && (running || job.id === watched || job.id === asked)

  return (
    <div className="scan">
      <div role="status" className="visually-hidden">
        {spoken ? announcement(job, library.name) : ''}
      </div>
      {running && (
        <div className="progress">
          <p>{job.state === 'running' ? job.message || text.running : text.waiting}</p>
          {job.total > 0 && (
            <>
              <progress max={job.total} value={job.done} aria-label={text.progressLabel} />
              <p className="hint">{text.count(job.done, job.total)}</p>
            </>
          )}
          <button
            type="button"
            aria-disabled={cancel.isPending}
            onClick={() => {
              if (!cancel.isPending) cancel.mutate(job.id, { onSuccess: onCancel })
            }}
          >
            {text.cancel}
          </button>
        </div>
      )}
      {cancel.isError && cancel.variables === job?.id && (
        <p className="error" role="alert">
          {errorText(cancel.error)}
        </p>
      )}
      {/* While offline, the only thing it could not read is the library, which is said above. */}
      {job && !running && <Outcome job={job} listFailures={library.status !== 'offline'} />}
    </div>
  )
}

function Outcome({ job, listFailures }: { job: Job; listFailures: boolean }) {
  if (job.state === 'queued' || job.state === 'running' || job.state === 'waiting') return null
  const unlisted = job.failure_count - job.failures.length
  return (
    <>
      <p className="hint">
        {text.ended[job.state]} {job.state === 'failed' && job.message}
      </p>
      {listFailures && job.failure_count > 0 && (
        <details>
          <summary>{text.failures(job.failure_count)}</summary>
          <ul className="failures">
            {job.failures.map((failure) => (
              <li key={failure.item}>
                <bdi className="path">{failure.item}</bdi>
                <span className="reason">{failure.reason}</span>
              </li>
            ))}
          </ul>
          {unlisted > 0 && <p className="hint">{text.moreFailures(unlisted)}</p>}
        </details>
      )}
    </>
  )
}
