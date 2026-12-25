// Writes src/api-types.ts from the server's OpenAPI schema, without a running server.
// With --check, fails instead if the committed file is out of date.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const web = join(import.meta.dirname, '..')
const schema = execFileSync('uv', ['run', '--locked', 'python', '-m', 'tankobox.web.openapi'], {
  cwd: join(web, '..'),
})
const scratch = mkdtempSync(join(tmpdir(), 'tankobox-api-'))
try {
  const input = join(scratch, 'openapi.json')
  writeFileSync(input, schema)
  execFileSync(
    join(web, 'node_modules', '.bin', 'openapi-typescript'),
    [input, '--enum-values', '--output', join(web, 'src', 'api-types.ts'), ...process.argv.slice(2)],
    { stdio: 'inherit' },
  )
} catch (error) {
  // The generator has said what is wrong. A stack trace would only hide it.
  process.exitCode = error.status ?? 1
} finally {
  rmSync(scratch, { recursive: true })
}
