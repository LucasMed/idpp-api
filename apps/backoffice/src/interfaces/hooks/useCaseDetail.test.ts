import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { CaseDetailPorts } from '../../application/ports/reviewCases'
import { Permission } from '../../domain/permissions'
import type { ReviewCaseDetail, VerificationResult } from '../../types'
import { useCaseDetail } from './useCaseDetail'

const verification: VerificationResult = {
  processing_run_id: 'run-1',
  extraction_sha256: 'a',
  validation_sha256: 'b',
  manifest_sha256: 'c',
  extraction_verified: true,
  validation_verified: true,
  manifest_verified: true,
}

const detail: ReviewCaseDetail = {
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
  document: {
    document_id: 'document-1',
    original_filename: 'invoice.pdf',
    mime_type: 'application/pdf',
    byte_size: 100,
    sha256: 'a'.repeat(64),
    created_at: '2026-01-01T00:00:00Z',
    submitted_by_username: 'submitter',
  },
  current_run: {
    processing_run_id: 'run-1',
    run_number: 1,
    kind: 'automated',
    status: 'needs_review',
    created_at: '2026-01-01T00:00:00Z',
    validation: {
      outcome: 'needs_review',
      reason_code: null,
      required_fields: [],
      missing_fields: [],
      needs_review_fields: [],
      fields: [
        {
          field: 'issuer_name',
          required: true,
          value: 'Old',
          validated_value: 'Old',
          state: 'accepted',
          reason_code: null,
          evidence_refs: [],
          source: 'human',
        },
      ],
      taxes: [],
    },
  },
  run_history: [],
  corrections: [],
  issues: [],
}

describe('useCaseDetail', () => {
  it('loads detail, computes corrections, and confirms them through gateways', async () => {
    const get = vi.fn().mockResolvedValue(detail)
    const verify = vi.fn().mockResolvedValue(verification)
    const batchCorrections = vi.fn().mockResolvedValue({ status: 'completed' })
    const ports = {
      reviewCases: {
        list: vi.fn(),
        get,
        assign: vi.fn().mockResolvedValue(undefined),
        cancel: vi.fn().mockResolvedValue(undefined),
        resolve: vi.fn(),
        reopen: vi.fn(),
      },
      processingRuns: {
        verify,
        correctField: vi.fn(),
        batchCorrections,
      },
      documents: {
        list: vi.fn().mockResolvedValue([]),
        contentUrl: vi.fn((documentId: string) => `/documents/${documentId}/content`),
      },
    } as unknown as CaseDetailPorts

    const { result } = renderHook(() =>
      useCaseDetail(ports, {
        caseId: 'case-1',
        permissions: [Permission.documentsCorrect, Permission.processingRunsVerify],
      }),
    )

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(get).toHaveBeenCalledWith('case-1')
    expect(verify).toHaveBeenCalledWith('run-1')
    expect(result.current.values).toEqual({ issuer_name: 'Old' })
    expect(result.current.changes).toHaveLength(0)
    expect(result.current.capabilities.canCorrect).toBe(true)
    expect(result.current.documentContentUrl('document-1')).toBe(
      '/documents/document-1/content',
    )

    act(() => {
      result.current.setFieldValue('issuer_name', 'New Co')
    })
    expect(result.current.changes).toHaveLength(1)

    await act(async () => {
      await result.current.confirmCorrections()
    })
    expect(batchCorrections).toHaveBeenCalledWith('run-1', {
      expected_run_id: 'run-1',
      corrections: [{ field: 'issuer_name', value: 'New Co', source: 'human' }],
    })
  })
})
