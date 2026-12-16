import { useState } from 'react'
import type { UploadPagePorts } from '../../application/ports/uploads'
import { uploadDocument } from '../../application/useCases/uploads'
import type { UploadResult } from '../../types'
import { errorMessage } from '../../utils'

export interface UseUploadPageResult {
  file: File | null
  result: UploadResult | null
  error: string
  uploading: boolean
  setFile: (file: File | null) => void
  submit: (form?: { reset: () => void }) => Promise<void>
}

export function useUploadPage(ports: UploadPagePorts): UseUploadPageResult {
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<UploadResult | null>(null)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const documentsPort = ports.documents

  async function submit(form?: { reset: () => void }): Promise<void> {
    if (!file) return
    setError('')
    setResult(null)
    setUploading(true)
    try {
      setResult(await uploadDocument(documentsPort, file))
      setFile(null)
      form?.reset()
    } catch (uploadError) {
      setError(errorMessage(uploadError))
    } finally {
      setUploading(false)
    }
  }

  return {
    file,
    result,
    error,
    uploading,
    setFile,
    submit,
  }
}
