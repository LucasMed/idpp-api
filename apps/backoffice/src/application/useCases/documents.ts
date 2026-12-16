import type { DocumentSummary } from '../../types'
import type { DocumentsListGateway } from '../ports/documents'

export async function loadDocumentsList(port: DocumentsListGateway): Promise<DocumentSummary[]> {
  return port.list()
}
