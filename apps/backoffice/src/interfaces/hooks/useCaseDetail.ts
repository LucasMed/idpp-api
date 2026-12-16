import { useCallback, useEffect, useMemo, useState } from 'react'
import type { CaseDetailPorts } from '../../application/ports/reviewCases'
import {
  assignReviewCase,
  cancelReviewCase,
  loadReviewCaseDetail,
  loadRunVerification,
  saveBatchCorrections,
} from '../../application/useCases/reviewCases'
import {
  buildCorrectionChanges,
  hasBlankCorrection as hasBlankCorrectionRule,
  initialFieldValues,
  isReviewCaseActionDisabled,
  reviewCaseCapabilities,
  type CorrectionChange,
  type FieldValues,
  type ReviewCaseCapabilities,
} from '../../domain/reviewCases'
import type { InvoiceFieldName, ReviewCaseDetail, VerificationResult } from '../../types'
import { errorMessage } from '../../utils'

export interface UseCaseDetailResult {
  detail: ReviewCaseDetail | null
  verification: VerificationResult | null
  values: FieldValues
  changes: CorrectionChange[]
  hasBlankCorrection: boolean
  previewOpen: boolean
  loading: boolean
  saving: boolean
  error: string
  notice: string
  capabilities: ReviewCaseCapabilities
  actionDisabled: boolean
  setFieldValue: (field: InvoiceFieldName, value: string) => void
  setPreviewOpen: (open: boolean) => void
  assignToMe: () => Promise<void>
  cancelCase: () => Promise<void>
  confirmCorrections: () => Promise<void>
  documentContentUrl: (documentId: string) => string
}

export function useCaseDetail(
  ports: CaseDetailPorts,
  options: { caseId: string; permissions: string[] },
): UseCaseDetailResult {
  const { caseId, permissions } = options
  const [detail, setDetail] = useState<ReviewCaseDetail | null>(null)
  const [verification, setVerification] = useState<VerificationResult | null>(null)
  const [values, setValues] = useState<FieldValues>({})
  const [previewOpen, setPreviewOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const capabilities = useMemo(() => reviewCaseCapabilities({ permissions }), [permissions])
  const reviewCasesPort = ports.reviewCases
  const processingRunsPort = ports.processingRuns

  const load = useCallback(async () => {
    setError('')
    const data = await loadReviewCaseDetail(reviewCasesPort, caseId)
    setDetail(data)
    setValues(initialFieldValues(data))
    setPreviewOpen(false)
    setVerification(await loadRunVerification(processingRunsPort, data, capabilities.canVerify))
  }, [capabilities.canVerify, caseId, processingRunsPort, reviewCasesPort])

  useEffect(() => {
    let active = true
    async function initialLoad() {
      try {
        await load()
      } catch (loadError) {
        if (active) setError(errorMessage(loadError))
      } finally {
        if (active) setLoading(false)
      }
    }
    void initialLoad()
    return () => {
      active = false
    }
  }, [load])

  const fields = useMemo(
    () => detail?.current_run?.validation?.fields ?? [],
    [detail],
  )
  const changes = useMemo(() => buildCorrectionChanges(fields, values), [fields, values])
  const hasBlankCorrection = useMemo(
    () => hasBlankCorrectionRule(fields, values),
    [fields, values],
  )
  const actionDisabled = detail ? isReviewCaseActionDisabled(detail.status, saving) : false

  function setFieldValue(field: InvoiceFieldName, value: string): void {
    setValues((current) => ({ ...current, [field]: value }))
  }

  async function refreshAfterAction(message: string): Promise<void> {
    try {
      await load()
      setNotice(message)
    } catch (loadError) {
      setError(errorMessage(loadError))
    }
  }

  async function assignToMe(): Promise<void> {
    setSaving(true)
    setError('')
    try {
      await assignReviewCase(reviewCasesPort, caseId)
      await refreshAfterAction('Case assigned to you.')
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  async function cancelCase(): Promise<void> {
    if (
      !window.confirm(
        'Cancel this review case? This action will be recorded in the audit trail.',
      )
    ) {
      return
    }
    setSaving(true)
    setError('')
    try {
      await cancelReviewCase(reviewCasesPort, caseId)
      await refreshAfterAction('Case cancelled.')
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  async function confirmCorrections(): Promise<void> {
    if (!detail?.current_run || changes.length === 0) return
    setSaving(true)
    setError('')
    try {
      const correction = await saveBatchCorrections(
        processingRunsPort,
        detail.current_run.processing_run_id,
        changes,
      )
      await refreshAfterAction(
        correction.status === 'completed'
          ? 'Corrections confirmed. Validation completed and the review case was closed.'
          : 'Corrections saved as a new run. More review is still required.',
      )
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  function documentContentUrl(documentId: string): string {
    return ports.documents.contentUrl(documentId)
  }

  return {
    detail,
    verification,
    values,
    changes,
    hasBlankCorrection,
    previewOpen,
    loading,
    saving,
    error,
    notice,
    capabilities,
    actionDisabled,
    setFieldValue,
    setPreviewOpen,
    assignToMe,
    cancelCase,
    confirmCorrections,
    documentContentUrl,
  }
}
