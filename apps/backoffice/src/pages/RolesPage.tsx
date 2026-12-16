import { Fragment, useMemo } from 'react'
import type { RolesPagePorts } from '../application/ports/roles'
import StatusBadge from '../components/StatusBadge'
import { groupPermissions, isProtectedRole, toggledPermission } from '../domain/roles'
import { useRolesPage } from '../interfaces/hooks/useRolesPage'
import type { PermissionDefinition } from '../types'

export default function RolesPage({ ports }: { ports: RolesPagePorts }) {
  const {
    assignablePermissions,
    canCreateRole,
    canSaveRoleEdit,
    code,
    createRole,
    description,
    editDescription,
    editName,
    editPermissions,
    editingCode,
    error,
    loading,
    name,
    notice,
    roles,
    saveRole,
    saving,
    selected,
    setCode,
    setDescription,
    setEditDescription,
    setEditPermissions,
    setEditName,
    setEditingCode,
    setName,
    setSelected,
    startEditing,
    toggleRoleActive,
  } = useRolesPage(ports)

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <p className="eyebrow">ACCESS CONTROL</p>
          <h1>Roles and permissions</h1>
          <p className="muted">
            Assign permissions from the application catalog to any role except the protected admin
            role, which always keeps its role-management permission.
          </p>
        </div>
      </section>

      {error && <div className="notice notice-error">{error}</div>}
      {notice && <div className="notice notice-success">{notice}</div>}

      <section className="panel">
        <p className="eyebrow">NEW ROLE</p>
        <h2>Create a role</h2>
        <form className="role-form" onSubmit={(event) => { event.preventDefault(); void createRole() }}>
          <label>
            <span>Code</span>
            <input
              maxLength={64}
              onChange={(event) => setCode(event.target.value)}
              pattern="[a-z][a-z0-9_]*"
              placeholder="intake_operator"
              required
              value={code}
            />
          </label>
          <label>
            <span>Name</span>
            <input
              maxLength={120}
              onChange={(event) => setName(event.target.value)}
              required
              value={name}
            />
          </label>
          <label className="role-wide-field">
            <span>Description</span>
            <input
              maxLength={1000}
              onChange={(event) => setDescription(event.target.value)}
              value={description}
            />
          </label>
          <div className="role-wide-field">
            <PermissionPicker
              onChange={setSelected}
              permissions={assignablePermissions}
              selected={selected}
            />
          </div>
          <div className="role-form-actions">
            <button className="button button-primary" disabled={saving || !canCreateRole} type="submit">
              {saving ? 'Saving…' : 'Create role'}
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="section-heading">
          <div>
            <p className="eyebrow">CATALOG</p>
            <h2>Roles</h2>
          </div>
          <span className="count-pill">{roles.length} roles</span>
        </div>
        {loading ? (
          <p className="muted">Loading roles…</p>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Role</th>
                  <th>Description</th>
                  <th>Permissions</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {roles.map((role) => (
                  <Fragment key={role.code}>
                    <tr>
                      <td>
                        <strong>{role.name}</strong>
                        <code className="role-code">{role.code}</code>
                        {role.is_system && <span className="role-tag">Built-in</span>}
                      </td>
                      <td>{role.description || '—'}</td>
                      <td>
                        <div className="role-permissions">
                          {role.permission_codes.map((permission) => (
                            <span className="role-permission" key={permission}>
                              {permission}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={role.is_active ? 'active' : 'inactive'} />
                      </td>
                      <td className="user-actions">
                        <button
                          className="button button-secondary button-small"
                          disabled={saving}
                          onClick={() => startEditing(role)}
                          type="button"
                        >
                          Edit
                        </button>
                        {isProtectedRole(role.code) ? (
                          <span className="role-protected">Protected</span>
                        ) : (
                          <button
                            className={
                              role.is_active
                                ? 'button button-danger button-small'
                                : 'button button-secondary button-small'
                            }
                            disabled={saving}
                            onClick={() => void toggleRoleActive(role)}
                            type="button"
                          >
                            {role.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        )}
                      </td>
                    </tr>
                    {editingCode === role.code && (
                      <tr>
                        <td colSpan={5}>
                          <form className="role-edit-form" onSubmit={(event) => { event.preventDefault(); void saveRole(role) }}>
                            <label>
                              <span>Name</span>
                              <input
                                maxLength={120}
                                onChange={(event) => setEditName(event.target.value)}
                                required
                                value={editName}
                              />
                            </label>
                            <label className="role-wide-field">
                              <span>Description</span>
                              <input
                                maxLength={1000}
                                onChange={(event) => setEditDescription(event.target.value)}
                                value={editDescription}
                              />
                            </label>
                            <div className="role-wide-field">
                              {isProtectedRole(role.code) ? (
                                <p className="muted">
                                  The protected admin role always keeps its role-management
                                  permission.
                                </p>
                              ) : (
                                <PermissionPicker
                                  onChange={setEditPermissions}
                                  permissions={assignablePermissions}
                                  selected={editPermissions}
                                />
                              )}
                            </div>
                            <div className="role-form-actions">
                              <button
                                className="button button-primary button-small"
                                disabled={saving || !canSaveRoleEdit}
                                type="submit"
                              >
                                Save changes
                              </button>
                              <button
                                className="button button-secondary button-small"
                                disabled={saving}
                                onClick={() => setEditingCode(null)}
                                type="button"
                              >
                                Cancel
                              </button>
                            </div>
                          </form>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function PermissionPicker({
  permissions,
  selected,
  onChange,
}: {
  permissions: PermissionDefinition[]
  selected: Set<string>
  onChange: (next: Set<string>) => void
}) {
  const groups = useMemo(() => groupPermissions(permissions), [permissions])
  return (
    <fieldset className="permission-picker">
      <legend>
        Permissions <span className="muted">{selected.size} selected</span>
      </legend>
      {groups.map(([group, items]) => (
        <div className="permission-group" key={group}>
          <p className="eyebrow">{group}</p>
          <div className="permission-grid">
            {items.map((permission) => (
              <label className="check-label" key={permission.code} title={permission.description}>
                <input
                  checked={selected.has(permission.code)}
                  onChange={() => onChange(toggledPermission(selected, permission.code))}
                  type="checkbox"
                />
                {permission.name}
              </label>
            ))}
          </div>
        </div>
      ))}
    </fieldset>
  )
}
