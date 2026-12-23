import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import { LibraryCard } from '../components/LibraryCard'
import { Heading, Loading } from '../components/Page'
import { jobsQuery, librariesQuery } from '../queries'
import { errorText, strings } from '../strings'

const text = strings.libraries

export function Libraries() {
  const libraries = useQuery(librariesQuery)
  const jobs = useQuery(jobsQuery)
  const error = libraries.error ?? jobs.error
  const focusHeading = () => document.querySelector<HTMLElement>('main h1')?.focus()

  return (
    <>
      <Heading>{text.title}</Heading>
      {error && (
        <p className="error" role="alert">
          {errorText(error)}
        </p>
      )}
      {libraries.isPending && <Loading />}
      {libraries.data?.length === 0 && <p>{text.none}</p>}
      {libraries.data?.map((library) => (
        <LibraryCard
          key={library.id}
          library={library}
          // Newest first, so this is the latest.
          job={jobs.data?.find((job) => job.kind === 'scan' && job.library_id === library.id)}
          onRemoved={focusHeading}
        />
      ))}
      {libraries.data && (
        <p>
          <Link to="/add" className="button">
            {text.add}
          </Link>
        </p>
      )}
      {!!libraries.data?.length && <p className="hint">{text.noBrowsing}</p>}
    </>
  )
}
