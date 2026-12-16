import type { CorrectFieldPayload } from '../../application/ports/reviewCases'
import type { ProcessingRun, VerificationResult } from '../../types'
import { httpClient } from '../http/client'

export interface CorrectedFieldPayload {
  field: string
  value: string
  source: string
}

export interface BatchCorrectionsPayload {
  expected_run_id: string
  corrections: CorrectedFieldPayload[]
}

export interface CorrectionResult {
  status: string
}

export const processingRunsApi = {
  get(runId: string): Promise<ProcessingRun> {
    return httpClient.get<ProcessingRun>(`/processing-runs/${runId}`)
  },

  verify(runId: string): Promise<VerificationResult> {
    return httpClient.get<VerificationResult>(`/processing-runs/${runId}/verification`)
  },

  correctField(runId: string, payload: CorrectFieldPayload): Promise<CorrectionResult> {
    return httpClient.post<CorrectionResult>(`/processing-runs/${runId}/corrections`, payload)
  },

  batchCorrections(
    runId: string,
    payload: BatchCorrectionsPayload,
  ): Promise<CorrectionResult> {
    return httpClient.post<CorrectionResult>(
      `/processing-runs/${runId}/corrections/batch`,
      payload,
    )
  },
}
