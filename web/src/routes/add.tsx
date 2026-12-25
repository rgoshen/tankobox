import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { type FormEvent, useEffect, useRef, useState } from 'react'

import { api } from '../api'
import { Field } from '../components/Field'
import { FolderPicker } from '../components/FolderPicker'
import { Heading } from '../components/Page'
import { TypeChoice } from '../components/TypeChoice'
import { librariesQuery, type Library, type Schemas } from '../queries'
import { errorText, strings } from '../strings'

const text = strings.add

export function AddLibrary() {
  const [local, setLocal] = useState(false)
  const [folder, setFolder] = useState<{ path: string; name: string }>()
  // Where the picker was, so that going back to it starts there.
  const [from, setFrom] = useState('')

  return (
    <>
      <Heading>{text.title}</Heading>
      {!local && (
        <button type="button" className="choice" onClick={() => setLocal(true)}>
          <strong>{text.local}</strong>
          <span>{text.localHint}</span>
        </button>
      )}
      {local && !folder && (
        <FolderPicker
          start={from}
          onChoose={(path, name) => {
            setFrom(path)
            setFolder({ path, name })
          }}
        />
      )}
      {folder && <Details folder={folder} onBack={() => setFolder(undefined)} />}
    </>
  )
}

function Details({ folder, onBack }: { folder: { path: string; name: string }; onBack: () => void }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [name, setName] = useState(folder.name.slice(0, 100))
  const [type, setType] = useState<Schemas['LibraryType']>('comics')
  const [unnamed, setUnnamed] = useState(false)
  const chosenType = useRef<HTMLInputElement>(null)
  const nameField = useRef<HTMLInputElement>(null)
  useEffect(() => chosenType.current?.focus(), [])

  const add = useMutation({
    mutationFn: () =>
      api<Library>('/api/libraries', { method: 'POST', json: { name, type, path: folder.path } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: librariesQuery.queryKey })
      await navigate({ to: '/' })
    },
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (add.isPending) return
    setUnnamed(!name.trim())
    if (name.trim()) add.mutate()
    else nameField.current?.focus()
  }

  return (
    <form onSubmit={submit} noValidate>
      <p>
        {text.chosen}{' '}
        {folder.path ? <bdi className="path">{folder.path}</bdi> : strings.folders.root}
      </p>
      <button type="button" onClick={onBack}>
        {text.changeFolder}
      </button>
      <p className="hint">{strings.allRequired}</p>
      <TypeChoice ref={chosenType} value={type} onChange={setType} />
      <Field
        ref={nameField}
        name="name"
        required
        label={text.name}
        value={name}
        maxLength={100}
        error={unnamed && !name.trim() ? text.missingName : undefined}
        onChange={(event) => setName(event.target.value)}
      />
      {add.isError && (
        <p className="error" role="alert">
          {errorText(add.error)}
        </p>
      )}
      <button type="submit" className="primary" aria-disabled={add.isPending}>
        {add.isPending ? text.submitting : text.submit}
      </button>
    </form>
  )
}
