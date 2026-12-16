import { describe, expect, it } from 'vitest'
import type { DocumentSummary, IntakeAttempt, ReviewCaseSummary } from '../types'
import { Permission } from './permissions'
import {
  activeReviewCaseCount,
  dashboardActivityView,
  dashboardCapabilities,
  failedAttemptCount,
  needsReviewDocumentCount,
} from './dashboard'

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

describe('dashboard domain rules', () => {
  it('derives capabilities and the submitter view from permissions', () => {
    expect(
      dashboardCapabilities({ permissions: [Permission.intakeAttemptsReadOwn] }),
    ).toEqual({
      canReadOwnAttempts: true,
      canReadAllAttempts: false,
      canReadDocuments: false,
      canReadCases: false,
      canUpload: false,
      submitterView: true,
    })

    expect(
      dashboardCapabilities({
        permissions: [
          Permission.intakeAttemptsReadAll,
          Permission.documentsReadAll,
          Permission.reviewCasesRead,
          Permission.documentsUpload,
        ],
      }),
    ).toEqual({
      canReadOwnAttempts: false,
      canReadAllAttempts: true,
      canReadDocuments: true,
      canReadCases: true,
      canUpload: true,
      submitterView: false,
    })
  })

  it('chooses the recent activity view', () => {
    expect(
      dashboardActivityView({
        submitterView: true,
        canReadOwnAttempts: true,
        canReadAllAttempts: false,
        canReadDocuments: false,
      }),
    ).toBe('attempts')
    expect(
      dashboardActivityView({
        submitterView: false,
        canReadOwnAttempts: false,
        canReadAllAttempts: true,
        canReadDocuments: false,
      }),
    ).toBe('attempts')
    expect(
      dashboardActivityView({
        submitterView: false,
        canReadOwnAttempts: false,
        canReadAllAttempts: false,
        canReadDocuments: true,
      }),
    ).toBe('documents')
    expect(
      dashboardActivityView({
        submitterView: false,
        canReadOwnAttempts: false,
        canReadAllAttempts: false,
        canReadDocuments: false,
      }),
    ).toBe('empty')
  })

  it('counts active cases, documents needing review, and failed attempts', () => {
    expect(
      activeReviewCaseCount([
        reviewCase({ status: 'open' }),
        reviewCase({ status: 'in_review' }),
        reviewCase({ status: 'resolved' }),
        reviewCase({ status: 'cancelled' }),
      ]),
    ).toBe(2)
    expect(
      needsReviewDocumentCount([
        documentSummary(),
        documentSummary({ latest_run: { ...documentSummary().latest_run!, status: 'completed' } }),
        documentSummary({ latest_run: null }),
      ]),
    ).toBe(1)
    expect(
      failedAttemptCount([
        attempt(),
        attempt({ status: 'completed' }),
        attempt({ status: 'rejected' }),
      ]),
    ).toBe(1)
  })
})
