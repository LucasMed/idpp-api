import type { DocumentSummary, UploadResult } from '../../types'
import { httpClient } from '../http/client'

export interface DocumentListQuery {
  limit?: number
  offset?: number
}

export const documentsApi = {
  list({ limit = 100, offset = 0 }: DocumentListQuery = {}): Promise<DocumentSummary[]> {
    return httpClient.get<DocumentSummary[]>(`/documents?limit=${limit}&offset=${offset}`)
  },

  upload(file: File): Promise<UploadResult> {
    const body = new FormData()
    body.append('file', file)
    return httpClient.postForm<UploadResult>('/documents', body)
  },

  contentUrl(documentId: string): string {
    return `/documents/${documentId}/content`
  },
}
