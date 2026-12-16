import { renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { DocumentsPagePorts } from '../../application/ports/documents'
import type { DocumentSummary } from '../../types'
import { useDocumentsPage } from './useDocumentsPage'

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

function createPorts(list: ReturnType<typeof vi.fn>): DocumentsPagePorts {
  return { documents: { list } } as unknown as DocumentsPagePorts
}

describe('useDocumentsPage', () => {
  it('loads documents through the gateway', async () => {
    const list = vi.fn().mockResolvedValue([document])
    const ports = createPorts(list)
    const { result } = renderHook(() => useDocumentsPage(ports))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(list).toHaveBeenCalledTimes(1)
    expect(result.current.documents).toEqual([document])
    expect(result.current.error).toBe('')
  })

  it('reports load errors', async () => {
    const list = vi.fn().mockRejectedValue(new Error('Documents failed'))
    const ports = createPorts(list)
    const { result } = renderHook(() => useDocumentsPage(ports))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.error).toBe('Documents failed')
    expect(result.current.documents).toEqual([])
  })
})
