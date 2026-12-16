import type { DashboardCapabilities } from '../../domain/dashboard'
import type { DocumentSummary, IntakeAttempt, ReviewCaseSummary } from '../../types'
import type { DashboardPorts } from '../ports/dashboard'

export interface DashboardData {
  attempts: IntakeAttempt[]
  documents: DocumentSummary[]
  cases: ReviewCaseSummary[]
}

export type DashboardLoadCapabilities = Pick<
  DashboardCapabilities,
  'canReadOwnAttempts' | 'canReadAllAttempts' | 'canReadDocuments' | 'canReadCases'
>

export async function loadDashboard(
  gateways: DashboardPorts,
  capabilities: DashboardLoadCapabilities,
): Promise<DashboardData> {
  const [attempts, documents, cases] = await Promise.all([
    capabilities.canReadOwnAttempts || capabilities.canReadAllAttempts
      ? gateways.intakeAttempts.list(8)
      : Promise.resolve([]),
    capabilities.canReadDocuments
      ? gateways.documents.list({ limit: 8, offset: 0 })
      : Promise.resolve([]),
    capabilities.canReadCases
      ? gateways.reviewCases.list({ limit: 100 })
      : Promise.resolve([]),
  ])
  return { attempts, documents, cases }
}
