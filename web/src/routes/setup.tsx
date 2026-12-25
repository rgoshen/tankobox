import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { type FormEvent, useEffect, useRef, useState } from 'react'

import { api, ApiError } from '../api'
import { CopyBlock } from '../components/CopyBlock'
import { Field } from '../components/Field'
import { Doorway, Heading } from '../components/Page'
import { isSignedIn, meQuery, type Schemas, setupQuery } from '../queries'
import { errorText, strings } from '../strings'
import { useOnReturn } from '../useOnReturn'

const text = strings.setup
type Name = 'code' | 'username' | 'password'
type Errors = Partial<Record<Name, string>>

// The server's rules. It checks them again.
function check({ code, username, password }: Record<Name, string>): Errors {
  const errors: Errors = {}
  if (!code.trim()) errors.code = text.missingCode
  if (!username.trim() || username.trim().length > 64) errors.username = text.badUsername
  if (password.length < 12 || password.length > 1024) errors.password = text.badPassword
  return errors
}

/** What the server refused, beside the field it is about. */
function fieldErrors(error: unknown): Errors {
  if (!(error instanceof ApiError)) return {}
  // A 403 is also how a request from somewhere else is refused, which is not the code's fault.
  if (error.status === 403 && /setup code/i.test(error.message)) return { code: text.wrongCode }
  if (error.status !== 422) return {}
  const errors: Errors = {}
  if (error.message.includes('body.code')) errors.code = text.wrongCode
  if (error.message.includes('body.username')) errors.username = text.badUsername
  if (error.message.includes('body.password')) errors.password = text.badPassword
  return errors
}

export function Setup() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [values, setValues] = useState({ code: '', username: '', password: '' })
  const [errors, setErrors] = useState<Errors>({})
  const form = useRef<HTMLFormElement>(null)

  // Whether this tab is creating the account, and so is the one to say what comes next.
  const creating = useRef(false)

  const create = useMutation({
    mutationFn: () => {
      creating.current = true
      return api<Schemas['User']>('/api/setup', { method: 'POST', json: values, expect401: true })
    },
    onSuccess: async (user) => {
      queryClient.setQueryData(meQuery.queryKey, user)
      // Next: where the library is.
      await navigate({ to: '/add' })
    },
    onError: async (error) => {
      creating.current = false
      if (error instanceof ApiError && error.status === 409) await navigate({ to: '/login' })
      else setErrors(fieldErrors(error))
    },
  })

  // The account may have been created in another tab since this one was opened.
  useOnReturn(async (stillHere) => {
    if ((await queryClient.fetchQuery(setupQuery)).needed) return
    const to = (await isSignedIn(queryClient)) ? '/' : '/login'
    if (stillHere() && !creating.current) await navigate({ to, replace: true })
  })

  useEffect(() => {
    const first = (['code', 'username', 'password'] as const).find((name) => errors[name])
    if (first) (form.current?.elements.namedItem(first) as HTMLInputElement | null)?.focus()
  }, [errors])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (create.isPending) return
    const found = check(values)
    setErrors(found)
    create.reset()
    if (Object.keys(found).length === 0) create.mutate()
  }

  const field = (name: Name) => ({
    name,
    required: true,
    label: text[name],
    value: values[name],
    error: errors[name],
    onChange: (event: { target: HTMLInputElement }) =>
      setValues((old) => ({ ...old, [name]: event.target.value })),
  })
  const formError = create.isError && Object.keys(fieldErrors(create.error)).length === 0

  return (
    <Doorway>
      <Heading>{text.title}</Heading>
      <p>{text.codeHelp}</p>
      <CopyBlock text={text.logCommand} label={strings.copy.logs} />
      <form ref={form} onSubmit={submit} noValidate>
        <p className="hint">{strings.allRequired}</p>
        <Field
          {...field('code')}
          autoComplete="one-time-code"
          autoCapitalize="characters"
          spellCheck={false}
        />
        <Field
          {...field('username')}
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
        />
        <Field
          {...field('password')}
          type="password"
          autoComplete="new-password"
          hint={text.passwordHint}
        />
        {formError && (
          <p className="error" role="alert">
            {errorText(create.error)}
          </p>
        )}
        <button type="submit" className="primary" aria-disabled={create.isPending}>
          {create.isPending ? text.submitting : text.submit}
        </button>
      </form>
    </Doorway>
  )
}
