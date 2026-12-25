/** Builds the image, unless TANKOBOX_IMAGE names one, and removes everything afterwards. */
import { execFileSync, spawnSync } from 'node:child_process'

import { docker, LABEL, ROOT, sweep } from './docker.ts'

/** The commit being tested, for the image's label. A copy without its history has none. */
function revision(): string {
  try {
    return execFileSync('git', ['-C', ROOT, 'rev-parse', 'HEAD'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim()
  } catch {
    return 'unknown'
  }
}

export default function setup(): () => void {
  const id = `tankobox-e2e-${process.pid}`
  const given = process.env.TANKOBOX_IMAGE
  const image = given || `${id}:test`
  if (!given) {
    // As tests/e2e/test_container.sh builds it.
    try {
      execFileSync(
        'docker',
        [
          'buildx', 'build', '--load', '-t', image,
          '--build-arg', `REVISION=${revision()}`,
          ROOT,
        ],
        { stdio: 'inherit' },
      )
    } catch (error) {
      // A build interrupted as it finishes may have made the image all the same.
      spawnSync('docker', ['image', 'rm', '-f', image], { stdio: 'ignore' })
      throw error
    }
  }
  process.env.TANKOBOX_E2E_RUN = id
  process.env.TANKOBOX_E2E_IMAGE = image
  return () => {
    sweep(`${LABEL}=${id}`)
    if (!given) docker('image', 'rm', '-f', image)
  }
}
