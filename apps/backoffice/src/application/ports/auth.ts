import type { AuthenticatedUser } from '../../types'

export interface AuthSessionPort {
  loginCsrf(): Promise<{ csrf_token: string }>
  login(
    username: string,
    password: string,
  ): Promise<{ user: AuthenticatedUser; csrf_token: string }>
  csrf(): Promise<{ csrf_token: string }>
  me(): Promise<AuthenticatedUser>
  logout(): Promise<void>
  changePassword(currentPassword: string, newPassword: string): Promise<void>
  setCsrfToken(token: string | null): void
  setUnauthorizedHandler(handler: (() => void) | null): void
}
