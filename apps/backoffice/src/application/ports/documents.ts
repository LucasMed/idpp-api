import type { DocumentSummary } from '../../types'

export interface DocumentsListGateway {
  list(query?: { limit?: number; offset?: number }): Promise<DocumentSummary[]>
}

export interface DocumentsPagePorts {
  documents: DocumentsListGateway
}
