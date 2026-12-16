import { useEffect, useMemo, useState } from 'react'
import type { ReviewQueuePorts } from '../../application/ports/reviewCases'
import { loadReviewQueue } from '../../application/useCases/reviewCases'
import { filterReviewCases } from '../../domain/reviewCases'
import { hasPermission, Permission } from '../../domain/permissions'
import type { DocumentSummary, ReviewCaseSummary } from '../../types'
import { errorMessage } from '../../utils'

export interface UseReviewQueueResult {
  cases: ReviewCaseSummary[]
  documents: DocumentSummary[]
  visibleCases: ReviewCaseSummary[]
  documentById: Map<string, DocumentSummary>
  status: string
  priority: string
  assignedOnly: boolean
  loading: boolean
  error: string
  setStatus: (value: string) => void
  setPriority: (value: string) => void
  setAssignedOnly: (value: boolean) => void
}

export function useReviewQueue(
  ports: ReviewQueuePorts,
  options: { permissions: string[] },
): UseReviewQueueResult {
  const { permissions } = options
  const [cases, setCases] = useState<ReviewCaseSummary[]>([])
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [status, setStatus] = useState('active')
  const [priority, setPriority] = useState('all')
  const [assignedOnly, setAssignedOnly] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const canReadDocuments = hasPermission({ permissions }, Permission.documentsReadAll)
  const reviewCasesPort = ports.reviewCases
  const documentsPort = ports.documents

  useEffect(() => {
    let active = true
    async function load() {
      setLoading(true)
      setError('')
      try {
        const data = await loadReviewQueue(
          { reviewCases: reviewCasesPort, documents: documentsPort },
          {
            status,
            assignedToMe: assignedOnly,
            canReadDocuments,
          },
        )
        if (active) {
          setCases(data.cases)
          setDocuments(data.documents)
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
  }, [assignedOnly, canReadDocuments, documentsPort, reviewCasesPort, status])

  const visibleCases = useMemo(
    () => filterReviewCases(cases, { status, priority }),
    [cases, priority, status],
  )
  const documentById = useMemo(
    () => new Map(documents.map((document) => [document.document_id, document])),
    [documents],
  )

  return {
    cases,
    documents,
    visibleCases,
    documentById,
    status,
    priority,
    assignedOnly,
    loading,
    error,
    setStatus,
    setPriority,
    setAssignedOnly,
  }
}
