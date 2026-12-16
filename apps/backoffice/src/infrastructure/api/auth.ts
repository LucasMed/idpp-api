import type { AuthSessionPort } from '../../application/ports/auth'
import type { AuthenticatedUser } from '../../types'
import { httpClient } from '../http/client'

export interface CsrfTokenResponse {
  csrf_token: string
}

export interface LoginResponse {
  user: AuthenticatedUser
  csrf_token: string
}

export const authApi: AuthSessionPort = {
  loginCsrf(): Promise<CsrfTokenResponse> {
    return httpClient.get<CsrfTokenResponse>('/auth/login-csrf')
  },

  login(username: string, password: string): Promise<LoginResponse> {
    return httpClient.post<LoginResponse>('/auth/login', { username, password })
  },

  csrf(): Promise<CsrfTokenResponse> {
    return httpClient.get<CsrfTokenResponse>('/auth/csrf')
  },

  me(): Promise<AuthenticatedUser> {
    return httpClient.get<AuthenticatedUser>('/auth/me')
  },

  logout(): Promise<void> {
    return httpClient.post<void>('/auth/logout')
  },

  changePassword(currentPassword: string, newPassword: string): Promise<void> {
    return httpClient.post<void>('/auth/change-password', {
      current_password: currentPassword,
      new_password: newPassword,
    })
  },

  setCsrfToken(token: string | null): void {
    httpClient.setCsrfToken(token)
  },

  setUnauthorizedHandler(handler: (() => void) | null): void {
    httpClient.setUnauthorizedHandler(handler)
  },
}
