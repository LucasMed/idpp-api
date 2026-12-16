export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export class HttpClient {
  private csrfToken: string | null = null
  private unauthorizedHandler: (() => void) | null = null

  setCsrfToken(token: string | null): void {
    this.csrfToken = token
  }

  setUnauthorizedHandler(handler: (() => void) | null): void {
    this.unauthorizedHandler = handler
  }

  async get<T>(path: string): Promise<T> {
    return this.request<T>(path, { method: 'GET' })
  }

  async post<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: 'POST',
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  }

  async patch<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>(path, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }

  async postForm<T>(path: string, body: FormData): Promise<T> {
    return this.request<T>(path, { method: 'POST', body })
  }

  private async request<T>(path: string, init: RequestInit): Promise<T> {
    const method = init.method ?? 'GET'
    const headers = new Headers(init.headers)
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) {
      if (!this.csrfToken) {
        throw new Error('A CSRF token is not available. Please sign in again.')
      }
      headers.set('X-CSRF-Token', this.csrfToken)
    }

    const response = await fetch(path, {
      ...init,
      headers,
      credentials: 'same-origin',
    })

    if (response.status === 401) this.unauthorizedHandler?.()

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
}

export const httpClient = new HttpClient()
