import { useEffect, useMemo, useState } from 'react'
import type { DashboardPorts } from '../../application/ports/dashboard'
import { loadDashboard } from '../../application/useCases/dashboard'
import {
  activeReviewCaseCount,
  dashboardActivityView,
  dashboardCapabilities,
  failedAttemptCount,
  needsReviewDocumentCount,
  type DashboardActivityView,
  type DashboardCapabilities,
} from '../../domain/dashboard'
import type {
  AuthenticatedUser,
  DocumentSummary,
  IntakeAttempt,
  ReviewCaseSummary,
} from '../../types'
import { errorMessage } from '../../utils'

export interface UseDashboardResult {
  attempts: IntakeAttempt[]
  documents: DocumentSummary[]
  cases: ReviewCaseSummary[]
  error: string
  loading: boolean
  capabilities: DashboardCapabilities
  activeCases: number
  needsReview: number
  failedAttempts: number
  activityView: DashboardActivityView
}

export function useDashboard(
  ports: DashboardPorts,
  options: { user: AuthenticatedUser },
): UseDashboardResult {
  const { user } = options
  const [attempts, setAttempts] = useState<IntakeAttempt[]>([])
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [cases, setCases] = useState<ReviewCaseSummary[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const capabilities = useMemo(() => dashboardCapabilities(user), [user])
  const {
    canReadAllAttempts,
    canReadCases,
    canReadDocuments,
    canReadOwnAttempts,
  } = capabilities
  const intakeAttemptsPort = ports.intakeAttempts
  const documentsPort = ports.documents
  const reviewCasesPort = ports.reviewCases

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const data = await loadDashboard(
          {
            intakeAttempts: intakeAttemptsPort,
            documents: documentsPort,
            reviewCases: reviewCasesPort,
          },
          {
            canReadOwnAttempts,
            canReadAllAttempts,
            canReadDocuments,
            canReadCases,
          },
        )
        if (active) {
          setAttempts(data.attempts)
          setDocuments(data.documents)
          setCases(data.cases)
        }
      } catch (loadError) {
        if (active) setError(errorMessage(loadError))
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [
    canReadAllAttempts,
    canReadCases,
    canReadDocuments,
    canReadOwnAttempts,
    documentsPort,
    intakeAttemptsPort,
    reviewCasesPort,
  ])

  const activeCases = useMemo(() => activeReviewCaseCount(cases), [cases])
  const needsReview = useMemo(() => needsReviewDocumentCount(documents), [documents])
  const failedAttempts = useMemo(() => failedAttemptCount(attempts), [attempts])
  const activityView = useMemo(() => dashboardActivityView(capabilities), [capabilities])

  return {
    attempts,
    documents,
    cases,
    error,
    loading,
    capabilities,
    activeCases,
    needsReview,
    failedAttempts,
    activityView,
  }
}
