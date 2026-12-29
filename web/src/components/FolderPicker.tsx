/** Chooses a folder under the libraries folder, as an ARIA listbox of the folders in the one
 * that is open, with breadcrumbs above it. */
import { useQuery } from '@tanstack/react-query'
import { type KeyboardEvent, useEffect, useId, useRef, useState } from 'react'

import { CopyBlock } from './CopyBlock'
import { foldersQuery } from '../queries'
import { errorText, strings } from '../strings'

const text = strings.folders
// With more than this many, a box to filter them by name is shown.
const FILTER_FROM = 20
const PAGE = 10

const fold = (name: string) => name.normalize('NFC').toLocaleLowerCase()

interface Props {
  /** The folder open at first. */
  start: string
  onChoose: (path: string, name: string) => void
  /** Said when the person moves through the folders, before they choose one. */
  onNavigate?: () => void
}

export function FolderPicker({ start, onChoose, onNavigate }: Props) {
  const [path, setPath] = useState(start)
  // By name, so that it stays put when the list is filtered or read again.
  const [activeName, setActiveName] = useState<string>()
  const [filter, setFilter] = useState('')
  const list = useRef<HTMLUListElement>(null)
  const mountHelp = useRef<HTMLElement>(null)
  const retry = useRef<HTMLButtonElement>(null)
  const id = useId()
  const listing = useQuery(foldersQuery(path))

  const all = listing.data?.folders ?? []
  const folders = filter ? all.filter((f) => fold(f.name).includes(fold(filter))) : all
  const active = Math.max(
    0,
    folders.findIndex((f) => f.name === activeName),
  )
  const activeId = folders.length ? `${id}-${active}` : undefined
  const names = path.split('/').filter(Boolean)
  const nothingMounted = !!listing.data && !path && !listing.data.mounted

  // When the picker opens, when the list comes back, and when it gives way to the
  // instructions or to an error, so that focus is never left on something that has gone.
  useEffect(() => {
    if (nothingMounted) mountHelp.current?.focus()
    else if (listing.isError) retry.current?.focus()
    else list.current?.focus()
  }, [nothingMounted, listing.isError])

  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView({ block: 'nearest' })
  }, [activeId])

  const go = (to: string, highlight?: string) => {
    onNavigate?.()
    setPath(to)
    setActiveName(highlight)
    setFilter('')
    list.current?.focus()
  }

  const up = () => {
    if (names.length) go(names.slice(0, -1).join('/'), names.at(-1))
  }

  const move = (to: number) => {
    setActiveName(folders[Math.min(Math.max(to, 0), folders.length - 1)]?.name)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    const folder = folders[active]
    const keys: Record<string, () => void> = {
      ArrowDown: () => move(active + 1),
      ArrowUp: () => move(active - 1),
      PageDown: () => move(active + PAGE),
      PageUp: () => move(active - PAGE),
      Home: () => move(0),
      End: () => move(folders.length - 1),
      Enter: () => folder && go(folder.path),
      ArrowRight: () => folder && go(folder.path),
      ArrowLeft: up,
      Backspace: up,
    }
    const action = keys[event.key]
    if (!action || event.altKey || event.ctrlKey || event.metaKey) return
    event.preventDefault()
    action()
  }

  if (nothingMounted) {
    return (
      <section className="mount-help" ref={mountHelp} tabIndex={-1} aria-labelledby={`${id}-nothing`}>
        <p id={`${id}-nothing`}>{text.nothingMounted}</p>
        <p>{text.notShared}</p>
        <CopyBlock text={text.compose} label={strings.copy.volume} />
        <p>{text.thenRestart}</p>
        <CopyBlock text={text.up} label={strings.copy.up} />
        <button type="button" onClick={() => void listing.refetch()}>
          {text.lookAgain}
        </button>
      </section>
    )
  }

  // Undefined at the top, which has no name of its own.
  const current = names.at(-1)
  const none = filter ? text.noMatch : path ? text.empty : text.emptyTop
  const keptApart = !path && all.length > 0
  return (
    <div className="picker">
      <nav aria-label={text.pathLabel}>
        <ol className="crumbs">
          {['', ...names].map((name, depth) => (
            <li key={depth}>
              <button
                type="button"
                aria-current={depth === names.length ? 'location' : undefined}
                onClick={() => go(names.slice(0, depth).join('/'), names[depth])}
              >
                <bdi>{depth ? name : text.root}</bdi>
              </button>
            </li>
          ))}
        </ol>
      </nav>

      {/* An option that can't be chosen is not read out on its own. */}
      <p role="status" className="visually-hidden">
        {listing.data && folders.length === 0 ? none : ''}
      </p>

      {listing.isError ? (
        <>
          <p className="error" role="alert">
            {errorText(listing.error)}
          </p>
          <button
            ref={retry}
            type="button"
            onClick={() => {
              if (path) go('')
              else void listing.refetch()
            }}
          >
            {path ? text.backToTop : strings.tryAgain}
          </button>
        </>
      ) : (
        <>
          <p className="hint" id={`${id}-help`}>
            {text.help}
          </p>
          {all.length > FILTER_FROM && (
            <div className="field">
              <label htmlFor={`${id}-filter`}>{text.filter}</label>
              <input
                id={`${id}-filter`}
                type="search"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              />
            </div>
          )}
          <ul
            ref={list}
            className="folders"
            role="listbox"
            tabIndex={0}
            aria-label={text.listLabel}
            aria-describedby={`${id}-help`}
            aria-activedescendant={activeId}
            aria-busy={listing.isPending}
            onKeyDown={onKeyDown}
          >
            {folders.map((folder, index) => (
              // The keyboard is handled by the listbox, which keeps the focus.
              <li
                key={folder.path}
                id={`${id}-${index}`}
                role="option"
                aria-selected={index === active}
                onClick={() => go(folder.path)}
              >
                <bdi>{folder.name}</bdi>
              </li>
            ))}
            {folders.length === 0 && (
              <li role="option" aria-selected={false} aria-disabled="true">
                {listing.isPending ? text.loading : none}
              </li>
            )}
          </ul>
        </>
      )}

      {keptApart && (
        <p className="hint" id={`${id}-apart`}>
          {text.keptApart}
        </p>
      )}

      <button
        type="button"
        className="primary"
        aria-describedby={keptApart ? `${id}-apart` : undefined}
        disabled={!listing.data}
        onClick={() => onChoose(path, current ?? strings.add.wholeName)}
      >
        {current ? (
          <>
            {text.use} “<bdi>{current}</bdi>”
          </>
        ) : (
          text.useWhole
        )}
      </button>
    </div>
  )
}
