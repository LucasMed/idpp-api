import type { ReviewCaseDetail, ReviewCaseSummary } from '../../types'
import { httpClient } from '../http/client'

export interface ReviewCaseQueueQuery {
  status?: string
  assignedToMe?: boolean
  limit?: number
}

export const reviewCasesApi = {
  list({
    status,
    assignedToMe = false,
    limit = 100,
  }: ReviewCaseQueueQuery = {}): Promise<ReviewCaseSummary[]> {
    const params = new URLSearchParams({ limit: String(limit) })
    if (status !== undefined) params.set('status', status)
    if (assignedToMe) params.set('assigned_to_me', 'true')
    return httpClient.get<ReviewCaseSummary[]>(`/review-cases?${params}`)
  },

  get(caseId: string): Promise<ReviewCaseDetail> {
    return httpClient.get<ReviewCaseDetail>(`/review-cases/${caseId}`)
  },

  assign(caseId: string): Promise<void> {
    return httpClient.post<void>(`/review-cases/${caseId}/assign`)
  },

  cancel(caseId: string): Promise<void> {
    return httpClient.post<void>(`/review-cases/${caseId}/cancel`)
  },
}
