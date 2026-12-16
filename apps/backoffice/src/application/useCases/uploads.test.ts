import { describe, expect, it, vi } from 'vitest'
import type { UploadResult } from '../../types'
import type { DocumentUploadGateway } from '../ports/uploads'
import { uploadDocument } from './uploads'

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

function createUploadGateway(overrides: Partial<DocumentUploadGateway> = {}): DocumentUploadGateway {
  return {
    upload: vi.fn().mockResolvedValue(uploadResult),
    ...overrides,
  }
}

describe('upload use cases', () => {
  it('delegates the selected file to the upload gateway', async () => {
    const documents = createUploadGateway()
    const file = new File(['content'], 'invoice.pdf', { type: 'application/pdf' })

    const result = await uploadDocument(documents, file)

    expect(documents.upload).toHaveBeenCalledWith(file)
    expect(result).toEqual(uploadResult)
  })
})
