import { describe, expect, it, vi } from 'vitest'
import type { DocumentSummary } from '../../types'
import type { DocumentsListGateway } from '../ports/documents'
import { loadDocumentsList } from './documents'

const document: DocumentSummary = {
  document_id: 'document-1',
  original_filename: 'invoice.pdf',
  mime_type: 'application/pdf',
  byte_size: 100,
  sha256: 'a',
  created_at: '2026-01-01T00:00:00Z',
  submitted_by_user_id: 'user-1',
  submitted_by_username: 'submitter',
  run_count: 1,
  latest_run: null,
  has_corrections: false,
  ai_value_modified: false,
}

function createDocumentsGateway(overrides: Partial<DocumentsListGateway> = {}): DocumentsListGateway {
  return {
    list: vi.fn().mockResolvedValue([document]),
    ...overrides,
  }
}

describe('documents use cases', () => {
  it('loads the document list through the gateway', async () => {
    const documents = createDocumentsGateway()

    const data = await loadDocumentsList(documents)

    expect(documents.list).toHaveBeenCalledTimes(1)
    expect(data).toEqual([document])
  })
})
