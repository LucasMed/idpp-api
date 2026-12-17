import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const PROJECT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const SCRIPT_PATH = resolve(PROJECT_ROOT, 'scripts/check-boundaries.mjs')

function runBoundaryCheck(sourceRoot?: string) {
  const args = [SCRIPT_PATH]
  if (sourceRoot) args.push(sourceRoot)
  return spawnSync('node', args, { cwd: PROJECT_ROOT, encoding: 'utf8' })
}

describe('layer boundary check', () => {
  it('passes on the current backoffice source tree', () => {
    const result = runBoundaryCheck()

    expect(result.status).toBe(0)
    expect(result.stdout).toContain('Layer boundaries OK')
  })

  it('detects deliberate domain, application, and presentation violations', () => {
    const fixtureRoot = mkdtempSync(join(tmpdir(), 'idpp-boundaries-'))
    try {
      mkdirSync(join(fixtureRoot, 'domain'), { recursive: true })
      mkdirSync(join(fixtureRoot, 'application'), { recursive: true })
      mkdirSync(join(fixtureRoot, 'pages'), { recursive: true })
      writeFileSync(
        join(fixtureRoot, 'domain', 'bad.ts'),
        "import { useState } from 'react'\nexport function load() { return fetch('/documents') }\n",
      )
      writeFileSync(
        join(fixtureRoot, 'application', 'bad.ts'),
        "import { documentsApi } from '../infrastructure/api/documents'\nexport const load = () => documentsApi.list()\n",
      )
      writeFileSync(
        join(fixtureRoot, 'pages', 'BadPage.tsx'),
        "import { documentsApi } from '../infrastructure/api/documents'\nexport default function BadPage() { return documentsApi ? null : null }\n",
      )

      const result = runBoundaryCheck(fixtureRoot)
      const output = `${result.stdout}\n${result.stderr}`

      expect(result.status).not.toBe(0)
      expect(output).toContain('domain/bad.ts')
      expect(output).toContain('[no-react]')
      expect(output).toContain('[no-browser-apis]')
      expect(output).toContain('application/bad.ts')
      expect(output).toContain('[no-infrastructure]')
      expect(output).toContain('pages/BadPage.tsx')
      expect(output).toContain('[presentation-no-infrastructure]')
    } finally {
      rmSync(fixtureRoot, { recursive: true, force: true })
    }
  })
})
