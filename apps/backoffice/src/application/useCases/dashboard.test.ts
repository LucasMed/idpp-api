import { describe, expect, it, vi } from 'vitest'
import type { DashboardCapabilities } from '../../domain/dashboard'
import type { DocumentSummary, IntakeAttempt, ReviewCaseSummary } from '../../types'
import type { DashboardPorts } from '../ports/dashboard'
import { loadDashboard } from './dashboard'

function createDashboardPorts(): DashboardPorts {
  return {
    intakeAttempts: { list: vi.fn().mockResolvedValue([] as IntakeAttempt[]) },
    documents: { list: vi.fn().mockResolvedValue([] as DocumentSummary[]) },
    reviewCases: { list: vi.fn().mockResolvedValue([] as ReviewCaseSummary[]) },
  }
}

const allCapabilities: DashboardCapabilities = {
  canReadOwnAttempts: false,
  canReadAllAttempts: true,
  canReadDocuments: true,
  canReadCases: true,
  canUpload: true,
  submitterView: false,
}

describe('dashboard use cases', () => {
  it('loads permitted dashboard data with the expected limits', async () => {
    const ports = createDashboardPorts()

    const data = await loadDashboard(ports, allCapabilities)

    expect(ports.intakeAttempts.list).toHaveBeenCalledWith(8)
    expect(ports.documents.list).toHaveBeenCalledWith({ limit: 8, offset: 0 })
    expect(ports.reviewCases.list).toHaveBeenCalledWith({ limit: 100 })
    expect(data).toEqual({ attempts: [], documents: [], cases: [] })
  })

  it('skips every disallowed gateway and returns empty collections', async () => {
    const ports = createDashboardPorts()

    const data = await loadDashboard(ports, {
      canReadOwnAttempts: false,
      canReadAllAttempts: false,
      canReadDocuments: false,
      canReadCases: false,
    })

    expect(ports.intakeAttempts.list).not.toHaveBeenCalled()
    expect(ports.documents.list).not.toHaveBeenCalled()
    expect(ports.reviewCases.list).not.toHaveBeenCalled()
    expect(data).toEqual({ attempts: [], documents: [], cases: [] })
  })

  it('loads attempts for a submitter view without fetching documents or cases', async () => {
    const ports = createDashboardPorts()

    await loadDashboard(ports, {
      canReadOwnAttempts: true,
      canReadAllAttempts: false,
      canReadDocuments: false,
      canReadCases: false,
    })

    expect(ports.intakeAttempts.list).toHaveBeenCalledWith(8)
    expect(ports.documents.list).not.toHaveBeenCalled()
    expect(ports.reviewCases.list).not.toHaveBeenCalled()
  })
})
