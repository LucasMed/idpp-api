import type { AuthenticatedUser } from '../../types'
import type { AuthSessionPort } from '../ports/auth'

export async function restoreSession(port: AuthSessionPort): Promise<AuthenticatedUser> {
  try {
    const currentUser = await port.me()
    const csrf = await port.csrf()
    port.setCsrfToken(csrf.csrf_token)
    return currentUser
  } catch (error) {
    port.setCsrfToken(null)
    throw error
  }
}

export async function login(
  port: AuthSessionPort,
  username: string,
  password: string,
): Promise<AuthenticatedUser> {
  try {
    const loginCsrf = await port.loginCsrf()
    port.setCsrfToken(loginCsrf.csrf_token)
    const response = await port.login(username, password)
    port.setCsrfToken(response.csrf_token)
    return response.user
  } catch (error) {
    port.setCsrfToken(null)
    throw error
  }
}

export async function logout(port: AuthSessionPort): Promise<void> {
  await port.logout()
  port.setCsrfToken(null)
}

export async function changePassword(
  port: AuthSessionPort,
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  await port.changePassword(currentPassword, newPassword)
}
