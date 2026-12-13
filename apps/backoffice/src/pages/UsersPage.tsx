import { useEffect, useState, type FormEvent } from 'react'
import { apiGet, apiPatch, apiPost, errorMessage } from '../api'
import StatusBadge from '../components/StatusBadge'
import type { RoleDefinition, User, UserRole } from '../types'

type CreatedUserResponse = User & { temporary_password?: string }
type CreatedTemporaryPassword = { username: string; password: string }

export default function UsersPage() {
  const [users, setUsers] = useState<User[]>([])
  const [roles, setRoles] = useState<RoleDefinition[]>([])
  const [draftNames, setDraftNames] = useState<Record<string, string>>({})
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [createdTemporaryPassword, setCreatedTemporaryPassword] =
    useState<CreatedTemporaryPassword | null>(null)
  const [role, setRole] = useState<UserRole>('reviewer')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [temporaryPasswords, setTemporaryPasswords] = useState<Record<string, string>>({})

  async function loadUsers() {
    const [userData, roleData] = await Promise.all([
      apiGet<User[]>('/admin/users'),
      apiGet<RoleDefinition[]>('/admin/roles'),
    ])
    setUsers(userData)
    setRoles(roleData)
  }

  useEffect(() => {
    let active = true
    Promise.all([
      apiGet<User[]>('/admin/users'),
      apiGet<RoleDefinition[]>('/admin/roles'),
    ])
      .then(([userData, roleData]) => {
        if (!active) return
        setUsers(userData)
        setRoles(roleData)
        setRole((current) => {
          if (roleData.some((candidate) => candidate.code === current && candidate.is_active)) {
            return current
          }
          const fallback =
            roleData.find((candidate) => candidate.code === 'reviewer' && candidate.is_active) ??
            roleData.find((candidate) => candidate.is_active && candidate.code !== 'admin') ??
            roleData.find((candidate) => candidate.is_active)
          return fallback?.code ?? current
        })
      })
      .catch((loadError: unknown) => {
        if (active) setError(errorMessage(loadError))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const assignableRoles = roles.filter((candidate) => candidate.is_active)

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setNotice('')
    setCreatedTemporaryPassword(null)
    setSaving(true)
    try {
      const payload =
        role === 'admin' ? { username, password, role } : { username, role }
      const created = await apiPost<CreatedUserResponse>('/admin/users', payload)
      setUsername('')
      setPassword('')
      if (created.temporary_password) {
        setCreatedTemporaryPassword({
          username: created.username,
          password: created.temporary_password,
        })
        setNotice('Account created. Copy the temporary password before sharing it.')
      } else {
        setNotice('Account created.')
      }
      await loadUsers()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function copyTemporaryPassword() {
    if (!createdTemporaryPassword) return
    setError('')
    try {
      await navigator.clipboard.writeText(createdTemporaryPassword.password)
      setNotice(`Temporary password copied for ${createdTemporaryPassword.username}.`)
    } catch (copyError) {
      setError(errorMessage(copyError))
    }
  }

  async function updateUser(userId: string, changes: Partial<Pick<User, 'username' | 'role' | 'is_active'>>) {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      await apiPatch<User>(`/admin/users/${userId}`, changes)
      setNotice('Account updated.')
      await loadUsers()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function revokeSessions(userId: string) {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      await apiPost<User>(`/admin/users/${userId}/revoke-sessions`)
      setNotice('Active sessions revoked.')
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  async function resetPassword(userId: string) {
    const temporaryPassword = temporaryPasswords[userId]?.trim() ?? ''
    if (temporaryPassword.length < 12) {
      setError('Temporary passwords must contain at least 12 characters.')
      return
    }
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const updated = await apiPost<User>(`/admin/users/${userId}/reset-password`, {
        temporary_password: temporaryPassword,
      })
      setTemporaryPasswords((current) => ({ ...current, [userId]: '' }))
      setNotice(`Temporary password set for ${updated.username}.`)
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <p className="eyebrow">ACCESS CONTROL</p>
          <h1>User management</h1>
          <p className="muted">Manage accounts and role-based access to the platform.</p>
        </div>
      </section>

      {error && <div className="notice notice-error">{error}</div>}
      {notice && <div className="notice notice-success">{notice}</div>}

      <section className="panel">
        <p className="eyebrow">NEW ACCOUNT</p>
        <h2>Create a user</h2>
        <form className="create-user-form" onSubmit={createUser}>
          <label>
            <span>Username</span>
            <input autoComplete="username" maxLength={120} onChange={(event) => setUsername(event.target.value)} required value={username} />
          </label>
          {role === 'admin' ? (
            <label>
              <span>Password</span>
              <input autoComplete="new-password" maxLength={1024} onChange={(event) => setPassword(event.target.value)} required type="password" value={password} />
            </label>
          ) : (
            <div>
              <p className="eyebrow">TEMPORARY PASSWORD</p>
              <p className="muted">A password will be generated and shown once after account creation.</p>
            </div>
          )}
          <label>
            <span>Role</span>
            <select
              onChange={(event) => {
                const nextRole = event.target.value as UserRole
                setRole(nextRole)
                if (nextRole !== 'admin') setPassword('')
              }}
              required
              value={role}
            >
              {assignableRoles.map((candidate) => (
                <option key={candidate.code} value={candidate.code}>
                  {candidate.name}
                </option>
              ))}
            </select>
          </label>
          <button className="button button-primary" disabled={saving} type="submit">
            {saving ? 'Saving…' : 'Create account'}
          </button>
        </form>
      </section>

      {createdTemporaryPassword && (
        <section className="panel" aria-live="polite">
          <div className="section-heading">
            <div>
              <p className="eyebrow">ONE-TIME CREDENTIAL</p>
              <h2>Temporary password for {createdTemporaryPassword.username}</h2>
            </div>
            <button
              className="button button-secondary"
              onClick={() => void copyTemporaryPassword()}
              type="button"
            >
              Copy password
            </button>
          </div>
          <p className="muted">Copy and share it securely. It will not appear here again after leaving this page.</p>
          <code>{createdTemporaryPassword.password}</code>
        </section>
      )}

      <section className="panel">
        <div className="section-heading">
          <div><p className="eyebrow">DIRECTORY</p><h2>Platform users</h2></div>
          <span className="count-pill">{users.length} accounts</span>
        </div>
        {loading ? <p className="muted">Loading users…</p> : (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Username</th><th>Role</th><th>Account status</th><th>Actions</th></tr></thead>
              <tbody>
                {users.map((user) => {
                  const nameDraft = draftNames[user.id] ?? user.username
                  return (
                    <tr key={user.id}>
                      <td>
                        <input
                          aria-label={`Username for ${user.username}`}
                          onChange={(event) => setDraftNames((current) => ({ ...current, [user.id]: event.target.value }))}
                          value={nameDraft}
                        />
                      </td>
                      <td>
                        <select
                          aria-label={`Role for ${user.username}`}
                          disabled={saving}
                          onChange={(event) => void updateUser(user.id, { role: event.target.value as UserRole })}
                          value={user.role}
                        >
                          {assignableRoles.map((candidate) => (
                            <option key={candidate.code} value={candidate.code}>
                              {candidate.name}
                            </option>
                          ))}
                          {!assignableRoles.some((candidate) => candidate.code === user.role) && (
                            <option value={user.role}>{user.role} (unavailable)</option>
                          )}
                        </select>
                      </td>
                      <td><StatusBadge status={user.is_active ? 'active' : 'inactive'} /></td>
                      <td className="user-actions">
                        {nameDraft.trim() !== user.username && (
                          <button
                            className="button button-secondary button-small"
                            disabled={saving || !nameDraft.trim()}
                            onClick={() => void updateUser(user.id, { username: nameDraft.trim() })}
                            type="button"
                          >Save name</button>
                        )}
                        <button
                          className={user.is_active ? 'button button-danger button-small' : 'button button-secondary button-small'}
                          disabled={saving}
                          onClick={() => void updateUser(user.id, { is_active: !user.is_active })}
                          type="button"
                        >{user.is_active ? 'Disable' : 'Enable'}</button>
                        <button
                          className="button button-secondary button-small"
                          disabled={saving}
                          onClick={() => void revokeSessions(user.id)}
                          type="button"
                        >Revoke sessions</button>
                        <input
                          aria-label={`Temporary password for ${user.username}`}
                          minLength={12}
                          onChange={(event) => setTemporaryPasswords((current) => ({
                            ...current,
                            [user.id]: event.target.value,
                          }))}
                          placeholder="Temporary password"
                          type="password"
                          value={temporaryPasswords[user.id] ?? ''}
                        />
                        <button
                          className="button button-secondary button-small"
                          disabled={saving || (temporaryPasswords[user.id]?.trim().length ?? 0) < 12}
                          onClick={() => void resetPassword(user.id)}
                          type="button"
                        >Reset password</button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
