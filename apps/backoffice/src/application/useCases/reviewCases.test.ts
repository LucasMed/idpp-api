import { describe, expect, it, vi } from 'vitest'
import type { CorrectionChange } from '../../domain/reviewCases'
import type { DocumentSummary, ReviewCaseDetail, ReviewCaseSummary, VerificationResult } from '../../types'
import type {
  DocumentsGateway,
  ProcessingRunsGateway,
  ReviewCasesGateway,
} from '../ports/reviewCases'
import {
  assignReviewCase,
  cancelReviewCase,
  loadReviewCaseDetail,
  loadReviewQueue,
  loadRunVerification,
  reopenReviewCase,
  resolveReviewCase,
  saveBatchCorrections,
  saveFieldCorrection,
} from './reviewCases'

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

function detail(overrides: Partial<ReviewCaseDetail> = {}): ReviewCaseDetail {
  return {
    ...summary(),
    document: null,
    current_run: {
      processing_run_id: 'run-1',
      run_number: 1,
      kind: 'automated',
      status: 'needs_review',
      created_at: '2026-01-01T00:00:00Z',
      validation: null,
    },
    run_history: [],
    corrections: [],
    issues: [],
    ...overrides,
  }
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

function createReviewCasesGateway(
  overrides: Partial<ReviewCasesGateway> = {},
): ReviewCasesGateway {
  return {
    list: vi.fn().mockResolvedValue([summary()]),
    get: vi.fn().mockResolvedValue(detail()),
    assign: vi.fn().mockResolvedValue(undefined),
    cancel: vi.fn().mockResolvedValue(undefined),
    resolve: vi.fn().mockResolvedValue(summary()),
    reopen: vi.fn().mockResolvedValue(summary()),
    ...overrides,
  }
}

function createDocumentsGateway(overrides: Partial<DocumentsGateway> = {}): DocumentsGateway {
  return {
    list: vi.fn().mockResolvedValue([] as DocumentSummary[]),
    contentUrl: vi.fn((documentId: string) => `/documents/${documentId}/content`),
    ...overrides,
  }
}

function createProcessingRunsGateway(
  overrides: Partial<ProcessingRunsGateway> = {},
): ProcessingRunsGateway {
  return {
    verify: vi.fn().mockResolvedValue(verification),
    correctField: vi.fn().mockResolvedValue({ status: 'completed' }),
    batchCorrections: vi.fn().mockResolvedValue({ status: 'completed' }),
    ...overrides,
  }
}

describe('review case use cases', () => {
  it('loads the queue with mapped filters and only fetches documents when permitted', async () => {
    const reviewCases = createReviewCasesGateway()
    const documents = createDocumentsGateway()

    const active = await loadReviewQueue(
      { reviewCases, documents },
      { status: 'active', assignedToMe: true, canReadDocuments: true },
    )

    expect(reviewCases.list).toHaveBeenCalledWith({
      status: undefined,
      assignedToMe: true,
    })
    expect(documents.list).toHaveBeenCalledTimes(1)
    expect(active.cases).toHaveLength(1)

    const open = await loadReviewQueue(
      { reviewCases, documents },
      { status: 'open', assignedToMe: false, canReadDocuments: false },
    )

    expect(reviewCases.list).toHaveBeenLastCalledWith({
      status: 'open',
      assignedToMe: false,
    })
    expect(documents.list).toHaveBeenCalledTimes(1)
    expect(open.documents).toEqual([])
  })

  it('loads detail and verification only when allowed and available', async () => {
    const reviewCases = createReviewCasesGateway()
    const processingRuns = createProcessingRunsGateway()
    const caseDetail = detail()

    const loaded = await loadReviewCaseDetail(reviewCases, 'case-1')
    expect(reviewCases.get).toHaveBeenCalledWith('case-1')
    expect(loaded).toEqual(caseDetail)

    expect(await loadRunVerification(processingRuns, caseDetail, false)).toBeNull()
    expect(processingRuns.verify).not.toHaveBeenCalled()

    expect(await loadRunVerification(processingRuns, detail({ current_run: null }), true)).toBeNull()
    expect(processingRuns.verify).not.toHaveBeenCalled()

    expect(await loadRunVerification(processingRuns, caseDetail, true)).toEqual(verification)
    expect(processingRuns.verify).toHaveBeenCalledWith('run-1')
  })

  it('delegates case actions through the review-cases gateway', async () => {
    const reviewCases = createReviewCasesGateway()
    const resolvePayload = {
      resolution_code: 'manual_review' as const,
      note: 'done',
      expected_run_id: 'run-1',
      expected_updated_at: '2026-01-01T00:00:00Z',
    }
    const reopenPayload = {
      reason: 'new_evidence' as const,
      expected_run_id: 'run-1',
      expected_updated_at: '2026-01-01T00:00:00Z',
    }

    await assignReviewCase(reviewCases, 'case-1')
    await cancelReviewCase(reviewCases, 'case-1')
    await resolveReviewCase(reviewCases, 'case-1', resolvePayload)
    await reopenReviewCase(reviewCases, 'case-1', reopenPayload)

    expect(reviewCases.assign).toHaveBeenCalledWith('case-1')
    expect(reviewCases.cancel).toHaveBeenCalledWith('case-1')
    expect(reviewCases.resolve).toHaveBeenCalledWith('case-1', resolvePayload)
    expect(reviewCases.reopen).toHaveBeenCalledWith('case-1', reopenPayload)
  })

  it('saves single and batch corrections through the processing-runs gateway', async () => {
    const processingRuns = createProcessingRunsGateway()

    await saveFieldCorrection(processingRuns, 'run-1', {
      field: 'issuer_name',
      value: 'Acme SA',
      expectedRunId: 'run-1',
    })
    expect(processingRuns.correctField).toHaveBeenCalledWith('run-1', {
      field: 'issuer_name',
      value: 'Acme SA',
      source: 'human',
      expected_run_id: 'run-1',
    })

    const changes: CorrectionChange[] = [
      {
        field: {
          field: 'issuer_name',
          required: true,
          value: 'Old',
          validated_value: 'Old',
          state: 'accepted',
          reason_code: null,
          evidence_refs: [],
          source: 'human',
        },
        previous: 'Old',
        next: 'New',
      },
    ]
    const result = await saveBatchCorrections(processingRuns, 'run-1', changes)
    expect(processingRuns.batchCorrections).toHaveBeenCalledWith('run-1', {
      expected_run_id: 'run-1',
      corrections: [{ field: 'issuer_name', value: 'New', source: 'human' }],
    })
    expect(result).toEqual({ status: 'completed' })
  })
})
