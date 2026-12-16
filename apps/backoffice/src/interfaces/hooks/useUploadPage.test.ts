import { act, renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { UploadPagePorts } from '../../application/ports/uploads'
import type { UploadResult } from '../../types'
import { useUploadPage } from './useUploadPage'

const uploadResult: UploadResult = {
  id: 'document-1',
  processing_run_id: 'run-1',
  run_number: 1,
  status: 'completed',
  original_filename: 'invoice.pdf',
  byte_size: 100,
  mime_type: 'application/pdf',
  sha256: 'a',
  validation: {
    outcome: 'accepted',
    reason_code: null,
    required_fields: [],
    missing_fields: [],
    needs_review_fields: [],
    fields: [],
    taxes: [],
  },
  validation_sha256: null,
  manifest_sha256: null,
  intake_attempt_id: 'attempt-1',
}

function createUploadPorts(upload: ReturnType<typeof vi.fn>): UploadPagePorts {
  return {
    documents: { upload },
  } as unknown as UploadPagePorts
}

describe('useUploadPage', () => {
  it('uploads the selected file, stores the result, clears the file, and resets the form', async () => {
    const upload = vi.fn().mockResolvedValue(uploadResult)
    const file = new File(['content'], 'invoice.pdf', { type: 'application/pdf' })
    const form = { reset: vi.fn() }
    const { result } = renderHook(() => useUploadPage(createUploadPorts(upload)))

    expect(result.current.file).toBeNull()
    expect(result.current.uploading).toBe(false)

    act(() => {
      result.current.setFile(file)
    })
    await act(async () => {
      await result.current.submit(form)
    })

    expect(upload).toHaveBeenCalledWith(file)
    expect(result.current.result).toEqual(uploadResult)
    expect(result.current.file).toBeNull()
    expect(result.current.error).toBe('')
    expect(result.current.uploading).toBe(false)
    expect(form.reset).toHaveBeenCalledTimes(1)
  })

  it('reports upload errors without clearing the selected file or resetting the form', async () => {
    const upload = vi.fn().mockRejectedValue(new Error('Upload failed'))
    const file = new File(['content'], 'invoice.pdf', { type: 'application/pdf' })
    const form = { reset: vi.fn() }
    const { result } = renderHook(() => useUploadPage(createUploadPorts(upload)))

    act(() => {
      result.current.setFile(file)
    })
    await act(async () => {
      await result.current.submit(form)
    })

    expect(result.current.error).toBe('Upload failed')
    expect(result.current.result).toBeNull()
    expect(result.current.file).toBe(file)
    expect(result.current.uploading).toBe(false)
    expect(form.reset).not.toHaveBeenCalled()
  })

  it('does nothing when submitted without a file', async () => {
    const upload = vi.fn()
    const form = { reset: vi.fn() }
    const { result } = renderHook(() => useUploadPage(createUploadPorts(upload)))

    await act(async () => {
      await result.current.submit(form)
    })

    expect(upload).not.toHaveBeenCalled()
    expect(form.reset).not.toHaveBeenCalled()
  })
})
