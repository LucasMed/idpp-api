import type {
  DocumentSummary,
  ReviewCaseDetail,
  ReviewCaseSummary,
  VerificationResult,
} from '../../types'

export interface ReviewCaseQueueQuery {
  status?: string
  assignedToMe?: boolean
  limit?: number
}

export interface ResolveReviewCasePayload {
  resolution_code: 'manual_review' | 'duplicate' | 'false_positive' | 'other'
  note?: string | null
  expected_run_id: string
  expected_updated_at: string
}

export interface ReopenReviewCasePayload {
  reason: 'correction_needed' | 'incorrect_resolution' | 'new_evidence'
  note?: string | null
  expected_run_id: string
  expected_updated_at: string
}

export interface ReviewCasesGateway {
  list(query?: ReviewCaseQueueQuery): Promise<ReviewCaseSummary[]>
  get(caseId: string): Promise<ReviewCaseDetail>
  assign(caseId: string): Promise<void>
  cancel(caseId: string): Promise<void>
  resolve(caseId: string, payload: ResolveReviewCasePayload): Promise<ReviewCaseSummary>
  reopen(caseId: string, payload: ReopenReviewCasePayload): Promise<ReviewCaseSummary>
}

export interface DocumentsGateway {
  list(query?: { limit?: number; offset?: number }): Promise<DocumentSummary[]>
  contentUrl(documentId: string): string
}

export interface CorrectionFieldPayload {
  field: string
  value: string
  source: string
}

export interface BatchCorrectionsPayload {
  expected_run_id: string
  corrections: CorrectionFieldPayload[]
}

export interface CorrectFieldPayload {
  field: string
  value: string
  source?: string
  expected_run_id?: string
}

export interface CorrectionStatusResponse {
  status: string
}

export interface ProcessingRunsGateway {
  verify(runId: string): Promise<VerificationResult>
  correctField(runId: string, payload: CorrectFieldPayload): Promise<CorrectionStatusResponse>
  batchCorrections(
    runId: string,
    payload: BatchCorrectionsPayload,
  ): Promise<CorrectionStatusResponse>
}

export interface ReviewQueuePorts {
  reviewCases: ReviewCasesGateway
  documents: DocumentsGateway
}

export interface CaseDetailPorts {
  reviewCases: ReviewCasesGateway
  processingRuns: ProcessingRunsGateway
  documents: DocumentsGateway
}
