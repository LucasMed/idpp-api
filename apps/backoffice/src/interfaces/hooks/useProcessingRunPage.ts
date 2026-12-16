import { useEffect, useMemo, useState } from 'react'
import type { ProcessingRunPagePorts } from '../../application/ports/processingRuns'
import { loadProcessingRun } from '../../application/useCases/processingRuns'
import { hasPermission, Permission } from '../../domain/permissions'
import type { ProcessingRun, VerificationResult } from '../../types'
import { errorMessage } from '../../utils'

export interface UseProcessingRunPageResult {
  run: ProcessingRun | null
  verification: VerificationResult | null
  error: string
  loading: boolean
  canVerify: boolean
}

export function useProcessingRunPage(
  ports: ProcessingRunPagePorts,
  options: { runId: string; permissions: string[] },
): UseProcessingRunPageResult {
  const { runId, permissions } = options
  const [run, setRun] = useState<ProcessingRun | null>(null)
  const [verification, setVerification] = useState<VerificationResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const canVerify = useMemo(
    () => hasPermission({ permissions }, Permission.processingRunsVerify),
    [permissions],
  )
  const processingRunsPort = ports.processingRuns

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const data = await loadProcessingRun(processingRunsPort, runId, canVerify)
        if (active) {
          setRun(data.run)
          setVerification(data.verification)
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
  }, [canVerify, processingRunsPort, runId])

  return {
    run,
    verification,
    error,
    loading,
    canVerify,
  }
}
