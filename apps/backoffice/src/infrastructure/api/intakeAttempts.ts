import type { IntakeAttempt } from '../../types'
import { httpClient } from '../http/client'

export const intakeAttemptsApi = {
  list(limit: number): Promise<IntakeAttempt[]> {
    return httpClient.get<IntakeAttempt[]>(`/intake-attempts?limit=${limit}`)
  },
}
