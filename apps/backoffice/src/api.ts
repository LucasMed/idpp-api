export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

let csrfToken: string | null = null
let unauthorizedHandler: (() => void) | null = null

export function setCsrfToken(token: string | null): void {
  csrfToken = token
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export async function apiGet<T>(path: string): Promise<T> {
  return request<T>(path, { method: 'GET' })
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

export async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export async function apiPostForm<T>(path: string, body: FormData): Promise<T> {
  return request<T>(path, { method: 'POST', body })
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const method = init.method ?? 'GET'
  const headers = new Headers(init.headers)
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) {
    if (!csrfToken) {
      throw new Error('A CSRF token is not available. Please sign in again.')
    }
    headers.set('X-CSRF-Token', csrfToken)
  }

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: 'same-origin',
  })

  if (response.status === 401) unauthorizedHandler?.()

  if (response.status === 204) {
    return undefined as T
  }

  const responseText = await response.text()
  if (!response.ok) {
    let message = `Request failed (${response.status}).`
    if (responseText) {
      try {
        const body: unknown = JSON.parse(responseText)
          if (typeof body === 'object' && body !== null && 'detail' in body) {
            message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
        } else {
          message = responseText
        }
      } catch {
        message = responseText
      }
    }
    throw new ApiError(message, response.status)
  }

  return JSON.parse(responseText) as T
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'An unexpected error occurred.'
}
