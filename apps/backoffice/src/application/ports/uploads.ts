import type { UploadResult } from '../../types'

export interface DocumentUploadGateway {
  upload(file: File): Promise<UploadResult>
}

export interface UploadPagePorts {
  documents: DocumentUploadGateway
}
