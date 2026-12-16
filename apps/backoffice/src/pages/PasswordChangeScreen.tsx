import { useState, type FormEvent } from 'react'
import type { AuthSessionPort } from '../application/ports/auth'
import { changePassword } from '../application/useCases/auth'
import type { AuthenticatedUser } from '../types'
import { errorMessage } from '../utils'

export default function PasswordChangeScreen({
  user,
  onChanged,
  authPort,
}: {
  user: AuthenticatedUser
  onChanged: () => void
  authPort: AuthSessionPort
}) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      await changePassword(authPort, currentPassword, newPassword)
      onChanged()
    } catch (changeError) {
      setError(errorMessage(changeError))
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="password-change-screen">
      <section className="password-change-card">
        <p className="eyebrow">SECURE ACCOUNT</p>
        <h1>Change your password</h1>
        <p className="muted">
          {user.username}, an administrator requires you to replace your temporary password.
        </p>
        {error && <div className="notice notice-error">{error}</div>}
        <form className="login-form" onSubmit={submit}>
          <label>
            <span>Temporary password</span>
            <input
              autoComplete="current-password"
              minLength={12}
              onChange={(event) => setCurrentPassword(event.target.value)}
              required
              type="password"
              value={currentPassword}
            />
          </label>
          <label>
            <span>New password</span>
            <input
              autoComplete="new-password"
              minLength={12}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              type="password"
              value={newPassword}
            />
          </label>
          <button className="button button-primary" disabled={saving} type="submit">
            {saving ? 'Saving…' : 'Set new password'}
          </button>
        </form>
      </section>
    </main>
  )
}

