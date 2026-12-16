import { renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { DashboardPorts } from '../../application/ports/dashboard'
import { Permission } from '../../domain/permissions'
import type {
  AuthenticatedUser,
  DocumentSummary,
  IntakeAttempt,
  ReviewCaseSummary,
} from '../../types'
import { useDashboard } from './useDashboard'

function reviewCase(overrides: Partial<ReviewCaseSummary> = {}): ReviewCaseSummary {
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

function documentSummary(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  return {
    document_id: 'document-1',
    original_filename: 'invoice.pdf',
    mime_type: 'application/pdf',
    byte_size: 100,
    sha256: 'a',
    created_at: '2026-01-01T00:00:00Z',
    submitted_by_user_id: 'user-1',
    submitted_by_username: 'submitter',
    run_count: 1,
    latest_run: {
      processing_run_id: 'run-1',
      run_number: 1,
      kind: 'automated',
      status: 'needs_review',
      created_at: '2026-01-01T00:00:00Z',
    },
    has_corrections: false,
    ai_value_modified: false,
    ...overrides,
  }
}

function attempt(overrides: Partial<IntakeAttempt> = {}): IntakeAttempt {
  return {
    id: 'attempt-1',
    document_id: null,
    channel: 'web',
    status: 'failed',
    failed_stage: null,
    error_code: null,
    display_message: null,
    retryable: true,
    original_filename: 'invoice.pdf',
    created_at: '2026-01-01T00:00:00Z',
    completed_at: null,
    ...overrides,
  }
}

function createPorts(
  intakeAttemptsList: ReturnType<typeof vi.fn>,
  documentsList: ReturnType<typeof vi.fn>,
  reviewCasesList: ReturnType<typeof vi.fn>,
): DashboardPorts {
  return {
    intakeAttempts: { list: intakeAttemptsList },
    documents: { list: documentsList },
    reviewCases: { list: reviewCasesList },
  } as unknown as DashboardPorts
}

function actor(permissions: string[]): AuthenticatedUser {
  return {
    id: 'user-1',
    username: 'alice',
    role: 'admin',
    is_active: true,
    must_change_password: false,
    permissions,
  }
}

describe('useDashboard', () => {
  it('loads permitted data and derives dashboard counts and capabilities', async () => {
    const intakeAttemptsList = vi
      .fn()
      .mockResolvedValue([attempt(), attempt({ id: 'attempt-2', status: 'completed' })])
    const documentsList = vi
      .fn()
      .mockResolvedValue([
        documentSummary(),
        documentSummary({ document_id: 'document-2', latest_run: null }),
      ])
    const reviewCasesList = vi
      .fn()
      .mockResolvedValue([
        reviewCase({ status: 'open' }),
        reviewCase({ id: 'case-2', status: 'in_review' }),
        reviewCase({ id: 'case-3', status: 'resolved' }),
      ])
    const ports = createPorts(intakeAttemptsList, documentsList, reviewCasesList)
    const user = actor([
      Permission.intakeAttemptsReadAll,
      Permission.documentsReadAll,
      Permission.reviewCasesRead,
      Permission.documentsUpload,
    ])

    const { result } = renderHook(() => useDashboard(ports, { user }))

    expect(result.current.loading).toBe(true)
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(intakeAttemptsList).toHaveBeenCalledWith(8)
    expect(documentsList).toHaveBeenCalledWith({ limit: 8, offset: 0 })
    expect(reviewCasesList).toHaveBeenCalledWith({ limit: 100 })
    expect(result.current.error).toBe('')
    expect(result.current.activeCases).toBe(2)
    expect(result.current.needsReview).toBe(1)
    expect(result.current.failedAttempts).toBe(1)
    expect(result.current.activityView).toBe('documents')
    expect(result.current.capabilities).toMatchObject({
      canReadAllAttempts: true,
      canReadDocuments: true,
      canReadCases: true,
      canUpload: true,
      submitterView: false,
    })
  })

  it('uses the submitter view with attempts only', async () => {
    const intakeAttemptsList = vi.fn().mockResolvedValue([attempt()])
    const documentsList = vi.fn()
    const reviewCasesList = vi.fn()
    const ports = createPorts(intakeAttemptsList, documentsList, reviewCasesList)
    const user = actor([Permission.intakeAttemptsReadOwn])

    const { result } = renderHook(() => useDashboard(ports, { user }))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(intakeAttemptsList).toHaveBeenCalledWith(8)
    expect(documentsList).not.toHaveBeenCalled()
    expect(reviewCasesList).not.toHaveBeenCalled()
    expect(result.current.failedAttempts).toBe(1)
    expect(result.current.activityView).toBe('attempts')
    expect(result.current.capabilities.submitterView).toBe(true)
    expect(result.current.capabilities.canUpload).toBe(false)
  })

  it('reports load errors', async () => {
    const intakeAttemptsList = vi.fn().mockRejectedValue(new Error('Dashboard failed'))
    const documentsList = vi.fn()
    const reviewCasesList = vi.fn()
    const ports = createPorts(intakeAttemptsList, documentsList, reviewCasesList)
    const user = actor([Permission.intakeAttemptsReadOwn])

    const { result } = renderHook(() => useDashboard(ports, { user }))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.error).toBe('Dashboard failed')
  })
})
