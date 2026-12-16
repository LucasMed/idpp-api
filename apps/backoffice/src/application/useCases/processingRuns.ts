import type { ProcessingRun, VerificationResult } from '../../types'
import type { ProcessingRunGateway } from '../ports/processingRuns'

export interface ProcessingRunData {
  run: ProcessingRun
  verification: VerificationResult | null
}

export async function loadProcessingRun(
  port: ProcessingRunGateway,
  runId: string,
  canVerify: boolean,
): Promise<ProcessingRunData> {
  const run = await port.get(runId)
  const verification = canVerify ? await port.verify(runId) : null
  return { run, verification }
}
