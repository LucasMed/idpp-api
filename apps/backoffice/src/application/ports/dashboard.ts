import type { DocumentSummary, IntakeAttempt, ReviewCaseSummary } from '../../types'

export interface DashboardIntakeAttemptsGateway {
  list(limit: number): Promise<IntakeAttempt[]>
}

export interface DashboardDocumentsGateway {
  list(query?: { limit?: number; offset?: number }): Promise<DocumentSummary[]>
}

export interface DashboardReviewCasesGateway {
  list(query?: { limit?: number }): Promise<ReviewCaseSummary[]>
}

export interface DashboardPorts {
  intakeAttempts: DashboardIntakeAttemptsGateway
  documents: DashboardDocumentsGateway
  reviewCases: DashboardReviewCasesGateway
}
