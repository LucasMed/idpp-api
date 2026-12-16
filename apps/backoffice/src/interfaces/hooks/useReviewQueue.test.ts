import { renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { ReviewQueuePorts } from '../../application/ports/reviewCases'
import { Permission } from '../../domain/permissions'
import type { ReviewCaseSummary } from '../../types'
import { useReviewQueue } from './useReviewQueue'

function summary(overrides: Partial<ReviewCaseSummary> = {}): ReviewCaseSummary {
  return {
    id: 'case-1',
    document_id: 'document-1',
    current_run_id: 'run-1',
    status: 'open',
    priority: 'normal',
    assigned_reviewer_user_id: null,
    resolution_code: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    resolved_at: null,
    ...overrides,
  }
}

describe('useReviewQueue', () => {
  it('loads the queue through gateways and filters active cases locally', async () => {
    const list = vi.fn().mockResolvedValue([
      summary({ id: 'open-high', status: 'open', priority: 'high' }),
      summary({ id: 'resolved-normal', status: 'resolved', priority: 'normal' }),
    ])
    const documentsList = vi.fn().mockResolvedValue([])
    const ports = {
      reviewCases: {
        list,
        get: vi.fn(),
        assign: vi.fn(),
        cancel: vi.fn(),
        resolve: vi.fn(),
        reopen: vi.fn(),
      },
      documents: {
        list: documentsList,
        contentUrl: vi.fn((documentId: string) => `/documents/${documentId}/content`),
      },
    } as unknown as ReviewQueuePorts

    const { result } = renderHook(() =>
      useReviewQueue(ports, { permissions: [Permission.documentsReadAll] }),
    )

    expect(result.current.loading).toBe(true)
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(list).toHaveBeenCalledWith({ status: undefined, assignedToMe: false })
    expect(documentsList).toHaveBeenCalledTimes(1)
    expect(result.current.visibleCases.map((item) => item.id)).toEqual(['open-high'])
    expect(result.current.documentById.size).toBe(0)
  })
})
