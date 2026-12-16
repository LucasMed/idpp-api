import { renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { ProcessingRunPagePorts } from '../../application/ports/processingRuns'
import { Permission } from '../../domain/permissions'
import type { ProcessingRun, VerificationResult } from '../../types'
import { useProcessingRunPage } from './useProcessingRunPage'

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

function createPorts(
  get: ReturnType<typeof vi.fn>,
  verify: ReturnType<typeof vi.fn>,
): ProcessingRunPagePorts {
  return {
    processingRuns: { get, verify },
  } as unknown as ProcessingRunPagePorts
}

describe('useProcessingRunPage', () => {
  it('loads the run and verification when permitted', async () => {
    const get = vi.fn().mockResolvedValue(run)
    const verify = vi.fn().mockResolvedValue(verification)
    const ports = createPorts(get, verify)

    const { result } = renderHook(() =>
      useProcessingRunPage(ports, {
        runId: 'run-1',
        permissions: [Permission.processingRunsVerify],
      }),
    )

    expect(result.current.loading).toBe(true)
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(get).toHaveBeenCalledWith('run-1')
    expect(verify).toHaveBeenCalledWith('run-1')
    expect(result.current.run).toEqual(run)
    expect(result.current.verification).toEqual(verification)
    expect(result.current.canVerify).toBe(true)
    expect(result.current.error).toBe('')
  })

  it('skips verification without the permission', async () => {
    const get = vi.fn().mockResolvedValue(run)
    const verify = vi.fn()
    const ports = createPorts(get, verify)

    const { result } = renderHook(() =>
      useProcessingRunPage(ports, { runId: 'run-1', permissions: [] }),
    )

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(get).toHaveBeenCalledWith('run-1')
    expect(verify).not.toHaveBeenCalled()
    expect(result.current.run).toEqual(run)
    expect(result.current.verification).toBeNull()
    expect(result.current.canVerify).toBe(false)
  })

  it('reports load errors and leaves the run empty', async () => {
    const get = vi.fn().mockRejectedValue(new Error('Run failed'))
    const verify = vi.fn()
    const ports = createPorts(get, verify)

    const { result } = renderHook(() =>
      useProcessingRunPage(ports, {
        runId: 'run-1',
        permissions: [Permission.processingRunsVerify],
      }),
    )

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.error).toBe('Run failed')
    expect(result.current.run).toBeNull()
    expect(result.current.verification).toBeNull()
    expect(verify).not.toHaveBeenCalled()
  })
})
