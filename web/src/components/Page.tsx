/** What every page is made of, and the pages that are about a page. */
import { type ErrorComponentProps, Link, useRouter } from '@tanstack/react-router'
import { type ReactNode, useEffect, useRef } from 'react'

import { errorText, strings } from '../strings'

/** The page's title. It takes focus when the page opens, so that a screen reader says where
 * the person now is and the next Tab starts from there. */
export function Heading({ children }: { children: string }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    document.title = `${children} – ${strings.appName}`
    // Without scrolling, as a page gone back to is put where it was left.
    heading.current?.focus({ preventScroll: true })
  }, [children])
  return (
    <h1 ref={heading} tabIndex={-1}>
      {children}
    </h1>
  )
}

/** A page for someone who is not signed in. */
export function Doorway({ children }: { children: ReactNode }) {
  return (
    <main className="doorway">
      <p className="wordmark">{strings.appName}</p>
      {children}
      {window.isSecureContext === false && <p className="notice">{strings.plainHttp}</p>}
    </main>
  )
}

export function Loading() {
  return <p className="loading">{strings.loading}</p>
}

export function LoadFailed({ error, reset }: ErrorComponentProps) {
  const router = useRouter()
  return (
    <main className="doorway">
      <p className="error" role="alert">
        {errorText(error)}
      </p>
      <button
        type="button"
        onClick={() => {
          reset()
          void router.invalidate()
        }}
      >
        {strings.tryAgain}
      </button>
    </main>
  )
}

/** Where the page is already inside the app. */
export function NothingHere() {
  return (
    <>
      <Heading>{strings.notFound.title}</Heading>
      <p>
        <Link to="/" className="tap">
          {strings.notFound.back}
        </Link>
      </p>
    </>
  )
}

export function NotFound() {
  return (
    <main className="doorway">
      <NothingHere />
    </main>
  )
}
