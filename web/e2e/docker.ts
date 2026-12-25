/** Docker, as the browser tests use it. Everything made is named `tankobox-e2e-*` and carries
 * the run's label, by which it is removed. */
import { execFileSync, spawnSync } from 'node:child_process'
import path from 'node:path'

export const ROOT = path.resolve(import.meta.dirname, '../..')
export const LABEL = 'tankobox-e2e.run'
export const LIMITS = ['--memory', '3g', '--cpus', '4']

export function run(): { id: string; image: string } {
  const { TANKOBOX_E2E_RUN: id, TANKOBOX_E2E_IMAGE: image } = process.env
  if (!id || !image) throw new Error('The global setup has not run')
  return { id, image }
}

export function docker(...args: string[]): string {
  return execFileSync('docker', args, {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    maxBuffer: 64 * 1024 * 1024,
  }).trim()
}

/** Everything a container has printed. `docker logs` passes its error output on as its own. */
export function containerLogs(name: string): string {
  const { status, stdout, stderr } = spawnSync('docker', ['logs', name], {
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  })
  if (status !== 0) throw new Error(`docker logs failed: ${stderr}`)
  return stdout + stderr
}

/** Removes the containers, then the volumes, that carry this label. */
export function sweep(label: string): void {
  const filter = ['--filter', `label=${label}`]
  const containers = docker('ps', '-aq', ...filter)
  if (containers) docker('rm', '-f', ...containers.split('\n'))
  const volumes = docker('volume', 'ls', '-q', ...filter)
  if (volumes) docker('volume', 'rm', '-f', ...volumes.split('\n'))
}
