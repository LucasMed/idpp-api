import type { UploadResult } from '../../types'
import type { DocumentUploadGateway } from '../ports/uploads'

export async function uploadDocument(
  port: DocumentUploadGateway,
  file: File,
): Promise<UploadResult> {
  return port.upload(file)
}
