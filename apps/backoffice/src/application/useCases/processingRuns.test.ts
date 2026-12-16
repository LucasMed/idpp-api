import { describe, expect, it, vi } from 'vitest'
import type { ProcessingRun, VerificationResult } from '../../types'
import type { ProcessingRunGateway } from '../ports/processingRuns'
import { loadProcessingRun } from './processingRuns'

const run: ProcessingRun = {
  processing_run_id: 'run-1',
  document_id: 'document-1',
  parent_run_id: null,
  run_number: 1,
  kind: 'automated',
  status: 'needs_review',
  original_filename: 'invoice.pdf',
  validation: {
    outcome: 'needs_review',
    reason_code: null,
    required_fields: [],
    missing_fields: [],
    needs_review_fields: [],
    fields: [],
    taxes: [],
  },
  validation_sha256: null,
  manifest_sha256: null,
}

const verification: VerificationResult = {
  processing_run_id: 'run-1',
  extraction_sha256: 'a',
  validation_sha256: 'b',
  manifest_sha256: 'c',
  extraction_verified: true,
  validation_verified: true,
  manifest_verified: true,
}

function createProcessingRunGateway(
  overrides: Partial<ProcessingRunGateway> = {},
): ProcessingRunGateway {
  return {
    get: vi.fn().mockResolvedValue(run),
    verify: vi.fn().mockResolvedValue(verification),
    ...overrides,
  }
}

describe('processing run use cases', () => {
  it('loads the run and its verification when permitted', async () => {
    const processingRuns = createProcessingRunGateway()

    const data = await loadProcessingRun(processingRuns, 'run-1', true)

    expect(processingRuns.get).toHaveBeenCalledWith('run-1')
    expect(processingRuns.verify).toHaveBeenCalledWith('run-1')
    expect(data).toEqual({ run, verification })
  })

  it('skips verification when the caller cannot verify', async () => {
    const processingRuns = createProcessingRunGateway()

    const data = await loadProcessingRun(processingRuns, 'run-1', false)

    expect(processingRuns.get).toHaveBeenCalledWith('run-1')
    expect(processingRuns.verify).not.toHaveBeenCalled()
    expect(data).toEqual({ run, verification: null })
  })

  it('does not verify when loading the run fails', async () => {
    const processingRuns = createProcessingRunGateway({
      get: vi.fn().mockRejectedValue(new Error('Run failed to load')),
    })

    await expect(loadProcessingRun(processingRuns, 'run-1', true)).rejects.toThrow(
      'Run failed to load',
    )
    expect(processingRuns.verify).not.toHaveBeenCalled()
  })
})
