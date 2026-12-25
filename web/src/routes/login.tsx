import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRouter, useSearch } from '@tanstack/react-router'
import { type FormEvent, useRef, useState } from 'react'

import { api, ApiError, safeReturnPath } from '../api'
import { CopyBlock } from '../components/CopyBlock'
import { Field } from '../components/Field'
import { Doorway, Heading } from '../components/Page'
import { isSignedIn, meQuery, type Schemas } from '../queries'
import { errorText, strings } from '../strings'
import { useOnReturn } from '../useOnReturn'

const text = strings.login

export function Login() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const { from } = useSearch({ from: '/login' })
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const usernameField = useRef<HTMLInputElement>(null)
  const passwordField = useRef<HTMLInputElement>(null)

  // Whether this tab is signing in, and so is the one to move on.
  const signingIn = useRef(false)

  const signIn = useMutation({
    mutationFn: () => {
      signingIn.current = true
      return api<Schemas['User']>('/api/login', {
        method: 'POST',
        json: { username, password },
        expect401: true,
      })
    },
    onSuccess: (user) => {
      queryClient.setQueryData(meQuery.queryKey, user)
      router.history.push(safeReturnPath(from))
    },
    // Ready to be typed again.
    onError: () => {
      signingIn.current = false
      passwordField.current?.focus()
    },
  })

  // This browser may have signed in from another tab since this one was opened.
  useOnReturn(async (stillHere) => {
    if (!(await isSignedIn(queryClient))) return
    if (stillHere() && !signingIn.current) router.history.replace(safeReturnPath(from))
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (signIn.isPending) return
    setSubmitted(true)
    signIn.reset()
    if (!username.trim()) usernameField.current?.focus()
    else if (!password) passwordField.current?.focus()
    else signIn.mutate()
  }

  const wrong = signIn.error instanceof ApiError && signIn.error.status === 401

  return (
    <Doorway>
      <Heading>{text.title}</Heading>
      <form onSubmit={submit} noValidate>
        <p className="hint">{strings.allRequired}</p>
        <Field
          ref={usernameField}
          name="username"
          required
          label={text.username}
          value={username}
          error={submitted && !username.trim() ? text.missingUsername : undefined}
          onChange={(event) => setUsername(event.target.value)}
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
        />
        <Field
          ref={passwordField}
          name="password"
          required
          type="password"
          label={text.password}
          value={password}
          error={submitted && !password ? text.missingPassword : undefined}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete="current-password"
        />
        {signIn.isError && (
          <p className="error" role="alert">
            {wrong ? text.wrong : errorText(signIn.error)}
          </p>
        )}
        <button type="submit" className="primary" aria-disabled={signIn.isPending}>
          {signIn.isPending ? text.submitting : text.submit}
        </button>
      </form>
      <details>
        <summary>{text.forgot}</summary>
        <CopyBlock text={text.resetCommand} label={strings.copy.reset} />
        <p className="hint">{text.otherName}</p>
      </details>
    </Doorway>
  )
}
