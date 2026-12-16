import type { ProcessingRun, VerificationResult } from '../../types'

export interface ProcessingRunGateway {
  get(runId: string): Promise<ProcessingRun>
  verify(runId: string): Promise<VerificationResult>
}

export interface ProcessingRunPagePorts {
  processingRuns: ProcessingRunGateway
}
