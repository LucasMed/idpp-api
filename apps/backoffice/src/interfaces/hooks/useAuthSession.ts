import { useEffect, useState } from 'react'
import { ApiError } from '../../application/errors'
import type { AuthSessionPort } from '../../application/ports/auth'
import {
  login as loginUseCase,
  logout as logoutUseCase,
  restoreSession,
} from '../../application/useCases/auth'
import type { AuthenticatedUser } from '../../types'
import { errorMessage } from '../../utils'

export interface UseAuthSessionResult {
  user: AuthenticatedUser | null
  loading: boolean
  error: string
  notice: string
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<boolean>
  finishPasswordChange: () => void
}

export function useAuthSession(port: AuthSessionPort): UseAuthSessionResult {
  const [user, setUser] = useState<AuthenticatedUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true
    async function restore() {
      try {
        const restoredUser = await restoreSession(port)
        if (active) setUser(restoredUser)
      } catch (loadError) {
        if (
          active &&
          (!(loadError instanceof ApiError) || loadError.status !== 401)
        ) {
          setError(errorMessage(loadError))
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    void restore()
    return () => {
      active = false
    }
  }, [port])

  useEffect(() => {
    port.setUnauthorizedHandler(
      user
        ? () => {
            port.setCsrfToken(null)
            setError('Your session has expired. Sign in again to continue.')
            setUser(null)
          }
        : null,
    )
    return () => port.setUnauthorizedHandler(null)
  }, [port, user])

  async function login(username: string, password: string): Promise<void> {
    setError('')
    setNotice('')
    try {
      const loggedInUser = await loginUseCase(port, username, password)
      setUser(loggedInUser)
    } catch (loginError) {
      setError(errorMessage(loginError))
    }
  }

  async function logout(): Promise<boolean> {
    setError('')
    try {
      await logoutUseCase(port)
      setUser(null)
      return true
    } catch (logoutError) {
      setError(errorMessage(logoutError))
      return false
    }
  }

  function finishPasswordChange(): void {
    port.setCsrfToken(null)
    setError('')
    setNotice('Password changed. Sign in again with your new password.')
    setUser(null)
  }

  return { user, loading, error, notice, login, logout, finishPasswordChange }
}
