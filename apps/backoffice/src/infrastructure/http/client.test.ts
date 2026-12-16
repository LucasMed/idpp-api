import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../application/errors'
import { HttpClient } from './client'

function response(status: number, body = ''): Response {
  return {
    status,
    ok: status >= 200 && status < 300,
    text: async () => body,
  } as Response
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('HttpClient', () => {
  it('sends credentials and parses JSON for GET requests', async () => {
    const fetchMock = vi.fn().mockResolvedValue(response(200, '{"ok":true}'))
    vi.stubGlobal('fetch', fetchMock)
    const client = new HttpClient()

    const result = await client.get<{ ok: boolean }>('/example')

    expect(result).toEqual({ ok: true })
    expect(fetchMock).toHaveBeenCalledWith(
      '/example',
      expect.objectContaining({ method: 'GET', credentials: 'same-origin' }),
    )
  })

  it('requires a CSRF token for mutating requests and attaches it with JSON headers', async () => {
    const fetchMock = vi.fn().mockResolvedValue(response(200, '{"id":1}'))
    vi.stubGlobal('fetch', fetchMock)
    const client = new HttpClient()

    await expect(client.post('/example', { name: 'test' })).rejects.toThrow(
      'A CSRF token is not available. Please sign in again.',
    )

    client.setCsrfToken('csrf-token')
    await client.post('/example', { name: 'test' })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = init.headers as Headers
    expect(init.method).toBe('POST')
    expect(init.body).toBe('{"name":"test"}')
    expect(headers.get('X-CSRF-Token')).toBe('csrf-token')
    expect(headers.get('Content-Type')).toBe('application/json')
  })

  it('sends PATCH with JSON and FormData without a JSON content type', async () => {
    const fetchMock = vi.fn().mockResolvedValue(response(200, '{}'))
    vi.stubGlobal('fetch', fetchMock)
    const client = new HttpClient()
    client.setCsrfToken('csrf-token')

    await client.patch('/example', { active: true })
    const form = new FormData()
    form.append('file', new File(['content'], 'invoice.pdf'))
    await client.postForm('/upload', form)

    const [, patchInit] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect((patchInit.headers as Headers).get('Content-Type')).toBe('application/json')
    expect(patchInit.body).toBe('{"active":true}')

    const [, formInit] = fetchMock.mock.calls[1] as [string, RequestInit]
    expect((formInit.headers as Headers).get('Content-Type')).toBeNull()
    expect(formInit.body).toBe(form)
  })

  it('returns undefined for 204 responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(204)))
    const client = new HttpClient()

    await expect(client.get('/example')).resolves.toBeUndefined()
  })

  it('invokes the unauthorized handler on 401 and throws ApiError with detail', async () => {
    const fetchMock = vi.fn().mockResolvedValue(response(401, '{"detail":"Signed out."}'))
    vi.stubGlobal('fetch', fetchMock)
    const client = new HttpClient()
    const unauthorizedHandler = vi.fn()
    client.setUnauthorizedHandler(unauthorizedHandler)

    const error = await client.get('/example').catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(401)
    expect((error as ApiError).message).toBe('Signed out.')
    expect(unauthorizedHandler).toHaveBeenCalledTimes(1)
  })

  it('falls back to a generic message when the error body has no detail', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(500)))
    const client = new HttpClient()

    await expect(client.get('/example')).rejects.toMatchObject({
      name: 'ApiError',
      status: 500,
      message: 'Request failed (500).',
    })
  })
})
