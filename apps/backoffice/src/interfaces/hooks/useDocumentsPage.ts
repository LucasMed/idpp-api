import { useEffect, useState } from 'react'
import type { DocumentsPagePorts } from '../../application/ports/documents'
import { loadDocumentsList } from '../../application/useCases/documents'
import type { DocumentSummary } from '../../types'
import { errorMessage } from '../../utils'

export interface UseDocumentsPageResult {
  documents: DocumentSummary[]
  error: string
  loading: boolean
}

export function useDocumentsPage(ports: DocumentsPagePorts): UseDocumentsPageResult {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const documentsPort = ports.documents

  useEffect(() => {
    let active = true
    loadDocumentsList(documentsPort)
      .then((data) => {
        if (active) setDocuments(data)
      })
      .catch((loadError: unknown) => {
        if (active) setError(errorMessage(loadError))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [documentsPort])

  return {
    documents,
    error,
    loading,
  }
}
