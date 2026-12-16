import { describe, expect, it, vi } from 'vitest'
import type { AuthenticatedUser } from '../../types'
import type { AuthSessionPort } from '../ports/auth'
import { changePassword, login, logout, restoreSession } from './auth'

const user: AuthenticatedUser = {
  id: 'user-1',
  username: 'operator',
  role: 'admin',
  is_active: true,
  must_change_password: false,
  permissions: ['users:read'],
}

function createPort(overrides: Partial<AuthSessionPort> = {}): AuthSessionPort {
  return {
    me: vi.fn().mockResolvedValue(user),
    csrf: vi.fn().mockResolvedValue({ csrf_token: 'csrf-token' }),
    loginCsrf: vi.fn().mockResolvedValue({ csrf_token: 'login-csrf' }),
    login: vi.fn().mockResolvedValue({ user, csrf_token: 'session-csrf' }),
    logout: vi.fn().mockResolvedValue(undefined),
    changePassword: vi.fn().mockResolvedValue(undefined),
    setCsrfToken: vi.fn(),
    setUnauthorizedHandler: vi.fn(),
    ...overrides,
  }
}

describe('auth use cases', () => {
  it('restores the session and stores the csrf token', async () => {
    const port = createPort()

    const restored = await restoreSession(port)

    expect(restored).toEqual(user)
    expect(port.csrf).toHaveBeenCalledTimes(1)
    expect(port.setCsrfToken).toHaveBeenCalledWith('csrf-token')
  })

  it('clears the csrf token when session restoration fails', async () => {
    const port = createPort({ me: vi.fn().mockRejectedValue(new Error('network down')) })

    await expect(restoreSession(port)).rejects.toThrow('network down')
    expect(port.setCsrfToken).toHaveBeenCalledWith(null)
  })

  it('logs in with the pre-login csrf token and stores the session token', async () => {
    const port = createPort()

    const loggedIn = await login(port, 'alice', 'secret')

    expect(loggedIn).toEqual(user)
    expect(port.loginCsrf).toHaveBeenCalledTimes(1)
    expect(port.login).toHaveBeenCalledWith('alice', 'secret')
    expect(port.setCsrfToken).toHaveBeenNthCalledWith(1, 'login-csrf')
    expect(port.setCsrfToken).toHaveBeenNthCalledWith(2, 'session-csrf')
  })

  it('clears the csrf token when login fails after fetching the pre-login token', async () => {
    const port = createPort({
      login: vi.fn().mockRejectedValue(new Error('Bad credentials.')),
    })

    await expect(login(port, 'alice', 'wrong')).rejects.toThrow('Bad credentials.')
    expect(port.setCsrfToken).toHaveBeenNthCalledWith(1, 'login-csrf')
    expect(port.setCsrfToken).toHaveBeenLastCalledWith(null)
  })

  it('logs out and clears the csrf token', async () => {
    const port = createPort()

    await logout(port)

    expect(port.logout).toHaveBeenCalledTimes(1)
    expect(port.setCsrfToken).toHaveBeenCalledWith(null)
  })

  it('does not clear the csrf token when logout fails', async () => {
    const port = createPort({ logout: vi.fn().mockRejectedValue(new Error('offline')) })

    await expect(logout(port)).rejects.toThrow('offline')
    expect(port.setCsrfToken).not.toHaveBeenCalled()
  })

  it('delegates password changes to the session port', async () => {
    const port = createPort()

    await changePassword(port, 'current', 'next')

    expect(port.changePassword).toHaveBeenCalledWith('current', 'next')
  })
})
