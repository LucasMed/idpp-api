import type { CorrectionChange } from '../../domain/reviewCases'
import type {
  DocumentSummary,
  ReviewCaseDetail,
  ReviewCaseSummary,
  VerificationResult,
} from '../../types'
import type {
  BatchCorrectionsPayload,
  DocumentsGateway,
  ProcessingRunsGateway,
  ReopenReviewCasePayload,
  ResolveReviewCasePayload,
  ReviewCasesGateway,
} from '../ports/reviewCases'

export interface ReviewQueueLoadOptions {
  status: string
  assignedToMe: boolean
  canReadDocuments: boolean
}

export interface ReviewQueueData {
  cases: ReviewCaseSummary[]
  documents: DocumentSummary[]
}

export async function loadReviewQueue(
  gateways: { reviewCases: ReviewCasesGateway; documents: DocumentsGateway },
  options: ReviewQueueLoadOptions,
): Promise<ReviewQueueData> {
  const [cases, documents] = await Promise.all([
    gateways.reviewCases.list({
      status:
        options.status !== 'all' && options.status !== 'active' ? options.status : undefined,
      assignedToMe: options.assignedToMe,
    }),
    options.canReadDocuments ? gateways.documents.list() : Promise.resolve([]),
  ])
  return { cases, documents }
}

export async function loadReviewCaseDetail(
  port: ReviewCasesGateway,
  caseId: string,
): Promise<ReviewCaseDetail> {
  return port.get(caseId)
}

export async function loadRunVerification(
  port: ProcessingRunsGateway,
  detail: ReviewCaseDetail,
  canVerify: boolean,
): Promise<VerificationResult | null> {
  if (!detail.current_run || !canVerify) return null
  return port.verify(detail.current_run.processing_run_id)
}

export async function assignReviewCase(port: ReviewCasesGateway, caseId: string): Promise<void> {
  await port.assign(caseId)
}

export async function cancelReviewCase(port: ReviewCasesGateway, caseId: string): Promise<void> {
  await port.cancel(caseId)
}

export async function resolveReviewCase(
  port: ReviewCasesGateway,
  caseId: string,
  payload: ResolveReviewCasePayload,
): Promise<ReviewCaseSummary> {
  return port.resolve(caseId, payload)
}

export async function reopenReviewCase(
  port: ReviewCasesGateway,
  caseId: string,
  payload: ReopenReviewCasePayload,
): Promise<ReviewCaseSummary> {
  return port.reopen(caseId, payload)
}

export interface CorrectionCommand {
  field: string
  value: string
  source?: string
  expectedRunId?: string
}

export async function saveFieldCorrection(
  port: ProcessingRunsGateway,
  runId: string,
  correction: CorrectionCommand,
): Promise<{ status: string }> {
  return port.correctField(runId, {
    field: correction.field,
    value: correction.value,
    source: correction.source ?? 'human',
    ...(correction.expectedRunId ? { expected_run_id: correction.expectedRunId } : {}),
  })
}

export async function saveBatchCorrections(
  port: ProcessingRunsGateway,
  runId: string,
  changes: CorrectionChange[],
): Promise<{ status: string }> {
  const payload: BatchCorrectionsPayload = {
    expected_run_id: runId,
    corrections: changes.map(({ field, next }) => ({
      field: field.field,
      value: next,
      source: 'human',
    })),
  }
  return port.batchCorrections(runId, payload)
}
