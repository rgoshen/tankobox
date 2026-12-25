/** Every word the web app shows, and how an error becomes words. */
import { ApiError } from './api'

export const strings = {
  appName: 'Tankobox',
  loading: 'Loading…',
  tryAgain: 'Try again',
  signOut: 'Sign out',
  allRequired: 'All fields are required.',
  plainHttp:
    'This connection is not encrypted, so others on the network could read your password. If Tankobox can be reached from outside your own network, put it behind HTTPS, for example with a reverse proxy.',
  setup: {
    title: 'Create your admin account',
    codeHelp:
      'Tankobox printed a one-time setup code in its log when it started. To see the log, run this with your container’s name:',
    logCommand: 'docker logs tankobox',
    code: 'Setup code',
    username: 'Username',
    password: 'Password',
    passwordHint: 'Use at least 12 characters.',
    submit: 'Create account',
    submitting: 'Creating account…',
    missingCode: 'Enter the setup code from the log.',
    wrongCode: 'That setup code is not right. The log shows the one from the latest start.',
    badUsername: 'Enter a username of 1 to 64 characters.',
    badPassword: 'The password needs at least 12 characters, and at most 1024.',
  },
  login: {
    title: 'Sign in',
    username: 'Username',
    password: 'Password',
    submit: 'Sign in',
    submitting: 'Signing in…',
    wrong: 'Wrong username or password.',
    missingUsername: 'Enter your username.',
    missingPassword: 'Enter your password.',
    forgot: 'Forgot the password? Run this in a terminal, with your container’s name:',
    resetCommand: 'docker exec -it tankobox tankobox reset-password',
  },
  libraries: {
    title: 'Libraries',
  },
  notFound: {
    title: 'Page not found',
    back: 'Go to your libraries',
  },
  errors: {
    generic: 'Something went wrong. Try again; if it keeps happening, check the Tankobox log.',
    unreachable: 'Tankobox can’t be reached. Check that it is running, then try again.',
    busy: 'Tankobox is busy. Try again in a moment.',
    signedOut: 'You have been signed out. Sign in again.',
    refused: 'Tankobox refused this request. Reload the page and try again.',
    tooManyAttempts: 'Too many attempts. Wait 15 minutes, then try again.',
    /** By the code the server sends. */
    codes: {
      database_busy: 'Tankobox is busy. Try again in a moment.',
      job_not_found: 'That scan is no longer there.',
      job_not_cancellable: 'That scan had already ended.',
      job_not_retryable: 'Only a scan with problems can be tried again.',
    } as Record<string, string>,
  },
}

// The server writes these reasons for the person using it.
const SHOWN_AS_SENT = [404, 409, 422]

export function errorText(error: unknown): string {
  if (!(error instanceof ApiError)) return strings.errors.generic
  if (error.code && strings.errors.codes[error.code]) return strings.errors.codes[error.code]!
  if (error.status === 0) return strings.errors.unreachable
  if (error.status === 401) return strings.errors.signedOut
  if (error.status === 403) return strings.errors.refused
  if (error.status === 429) return strings.errors.tooManyAttempts
  if (error.status === 503) return strings.errors.busy
  // A request the server could not parse is our fault, and its words are for a programmer.
  if (SHOWN_AS_SENT.includes(error.status) && error.message && !error.message.startsWith('body.'))
    return error.message
  return strings.errors.generic
}
