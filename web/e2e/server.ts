/** One Tankobox container of its own for a test, run as compose.example.yml runs it. */
import { randomBytes } from 'node:crypto'
import { chmodSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

import { containerLogs, docker, LABEL, LIMITS, ROOT, run, sweep } from './docker.ts'

export const USERNAME = 'admin'

let made = 0

export class Server {
  readonly name: string
  readonly password = randomBytes(12).toString('hex')
  /** A folder on this computer, mounted read-only, as `/libraries/comics` unless told. */
  readonly library: string
  url = ''
  private readonly label: string

  constructor() {
    this.name = `${run().id}-${process.env.TEST_WORKER_INDEX}-${made++}`
    this.label = `${LABEL}.test=${this.name}`
    this.library = mkdtempSync(path.join(tmpdir(), 'tankobox-e2e-'))
    chmodSync(this.library, 0o755)
  }

  private labels(): string[] {
    return ['--label', `${LABEL}=${run().id}`, '--label', this.label]
  }

  private volume(kind: string): string {
    const name = `${this.name}-${kind}`
    docker('volume', 'create', ...this.labels(), name)
    return name
  }

  /** Makes a set of invented comics (tests/e2e/make_comics.py) where the server will look. */
  private makeComics(set: string, into: string, user: string[]): void {
    docker(
      'run', '--rm', '--name', `${this.name}-make`, ...this.labels(), ...LIMITS, ...user,
      '-e', 'HOME=/tmp',
      '-v', `${path.join(ROOT, 'tests')}:/tests:ro`,
      '-v', `${into}:/out`,
      '--entrypoint', 'python', run().image,
      '/tests/e2e/make_comics.py', '/tests', '/out', set,
    )
  }

  /**
   * `inVolume` keeps the comics in a Docker volume, which is far quicker for very many.
   * `mountAt` is where the container sees them.
   */
  async start(set: string, { inVolume = false, mountAt = '/libraries/comics' } = {}): Promise<void> {
    let comics = this.library
    if (inVolume) {
      comics = this.volume('comics')
      this.makeComics(set, comics, [])
    } else {
      const me = `${process.getuid?.()}:${process.getgid?.()}`
      this.makeComics(set, comics, ['--user', me])
    }
    docker(
      'run', '-d', '--name', this.name, ...this.labels(), ...LIMITS,
      '--stop-timeout', '30', '-p', '127.0.0.1::8080',
      '--read-only', '--tmpfs', '/tmp', '--cap-drop', 'ALL', '--cap-add', 'CHOWN',
      '--cap-add', 'DAC_READ_SEARCH', '--cap-add', 'SETGID', '--cap-add', 'SETUID',
      '--security-opt', 'no-new-privileges:true',
      '-v', `${this.volume('config')}:/config`,
      '-v', `${comics}:${mountAt}:ro`,
      run().image,
    )
    const published = docker('port', this.name, '8080/tcp').split('\n')[0]!
    this.url = `http://127.0.0.1:${published.split(':').at(-1)}`
    await this.healthy()
  }

  private async healthy(): Promise<void> {
    const deadline = Date.now() + 180_000
    for (;;) {
      const state = docker('inspect', '-f', '{{.State.Status}} {{.State.Health.Status}}', this.name)
      if (state === 'running healthy') return
      if (state !== 'running starting') throw new Error(`the server is ${state}`)
      if (Date.now() > deadline) throw new Error('the server did not become healthy')
      await new Promise((resolve) => setTimeout(resolve, 250))
    }
  }

  logs(): string {
    return containerLogs(this.name)
  }

  setupCode(): string {
    const code = /Setup code: ([^"]+)"/.exec(this.logs())?.[1]
    if (!code) throw new Error('no setup code in the log')
    return code
  }

  remove(): void {
    sweep(this.label)
    rmSync(this.library, { recursive: true, force: true })
  }
}
