import type { UsersPagePorts } from '../application/ports/users'
import StatusBadge from '../components/StatusBadge'
import { canSaveUsername, isTemporaryPasswordValid, usernameDraftChanged } from '../domain/users'
import { useUsersPage } from '../interfaces/hooks/useUsersPage'

export default function UsersPage({
  permissions,
  ports,
}: {
  permissions: string[]
  ports: UsersPagePorts
}) {
  const {
    assignableRoles,
    canCreateAccounts,
    canManageRoles,
    canManageUsers,
    canReadUsers,
    copyTemporaryPassword,
    createUser,
    createdTemporaryPassword,
    draftNames,
    error,
    loading,
    notice,
    password,
    resetPassword,
    revokeSessions,
    role,
    saving,
    setDraftName,
    setPassword,
    setRole,
    setTemporaryPassword,
    setUsername,
    temporaryPasswords,
    updateUser,
    username,
    users,
  } = useUsersPage(ports, { permissions })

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

      {canCreateAccounts && <section className="panel">
        <p className="eyebrow">NEW ACCOUNT</p>
        <h2>Create a user</h2>
        <form className="create-user-form" onSubmit={(event) => { event.preventDefault(); void createUser() }}>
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
              onChange={(event) => setRole(event.target.value)}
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
      </section>}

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

      {canReadUsers && <section className="panel">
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
                        {canManageUsers ? (
                          <input
                            aria-label={`Username for ${user.username}`}
                            onChange={(event) => setDraftName(user.id, event.target.value)}
                            value={nameDraft}
                          />
                        ) : user.username}
                      </td>
                      <td>
                        {canManageUsers && canManageRoles ? <select
                          aria-label={`Role for ${user.username}`}
                          disabled={saving}
                          onChange={(event) => void updateUser(user.id, { role: event.target.value })}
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
                        </select> : user.role}
                      </td>
                      <td><StatusBadge status={user.is_active ? 'active' : 'inactive'} /></td>
                      <td className="user-actions">
                        {canManageUsers && usernameDraftChanged(user, nameDraft) && (
                          <button
                            className="button button-secondary button-small"
                            disabled={saving || !canSaveUsername(nameDraft)}
                            onClick={() => void updateUser(user.id, { username: nameDraft.trim() })}
                            type="button"
                          >Save name</button>
                        )}
                        {canManageUsers && <button
                          className={user.is_active ? 'button button-danger button-small' : 'button button-secondary button-small'}
                          disabled={saving}
                          onClick={() => void updateUser(user.id, { is_active: !user.is_active })}
                          type="button"
                        >{user.is_active ? 'Disable' : 'Enable'}</button>}
                        {canManageUsers && <button
                          className="button button-secondary button-small"
                          disabled={saving}
                          onClick={() => void revokeSessions(user.id)}
                          type="button"
                        >Revoke sessions</button>}
                        {canManageUsers && <input
                          aria-label={`Temporary password for ${user.username}`}
                          minLength={12}
                          onChange={(event) => setTemporaryPassword(user.id, event.target.value)}
                          placeholder="Temporary password"
                          type="password"
                          value={temporaryPasswords[user.id] ?? ''}
                        />}
                        {canManageUsers && <button
                          className="button button-secondary button-small"
                          disabled={saving || !isTemporaryPasswordValid(temporaryPasswords[user.id] ?? '')}
                          onClick={() => void resetPassword(user.id)}
                          type="button"
                        >Reset password</button>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>}
    </div>
  )
}
