import { Fragment, useEffect, useMemo, useState, type FormEvent } from 'react'
import { apiGet, apiPatch, apiPost, errorMessage } from '../api'
import StatusBadge from '../components/StatusBadge'
import type { PermissionDefinition, RoleDefinition } from '../types'

const PROTECTED_PERMISSION = 'roles:manage'
const PROTECTED_ROLE = 'admin'

type PermissionGroup = [string, PermissionDefinition[]]

function groupPermissions(permissions: PermissionDefinition[]): PermissionGroup[] {
  const groups = new Map<string, PermissionDefinition[]>()
  for (const permission of permissions) {
    const prefix = permission.code.split(':')[0]
    const group = groups.get(prefix) ?? []
    group.push(permission)
    groups.set(prefix, group)
  }
  return [...groups.entries()].sort(([left], [right]) => left.localeCompare(right))
}

function toggled(current: Set<string>, value: string): Set<string> {
  const next = new Set(current)
  if (next.has(value)) next.delete(value)
  else next.add(value)
  return next
}

function sortedCodes(codes: Set<string>): string[] {
  return [...codes].sort()
}

export default function RolesPage() {
  const [roles, setRoles] = useState<RoleDefinition[]>([])
  const [permissions, setPermissions] = useState<PermissionDefinition[]>([])
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [editingCode, setEditingCode] = useState<string | null>(null)
  const [editName, setEditName] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editPermissions, setEditPermissions] = useState<Set<string>>(new Set())
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)

  async function loadRoles() {
    const [roleData, permissionData] = await Promise.all([
      apiGet<RoleDefinition[]>('/admin/roles'),
      apiGet<PermissionDefinition[]>('/admin/permissions'),
    ])
    setRoles(roleData)
    setPermissions(permissionData)
  }

  useEffect(() => {
    let active = true
    Promise.all([
      apiGet<RoleDefinition[]>('/admin/roles'),
      apiGet<PermissionDefinition[]>('/admin/permissions'),
    ])
      .then(([roleData, permissionData]) => {
        if (!active) return
        setRoles(roleData)
        setPermissions(permissionData)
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

  const assignablePermissions = useMemo(
    () => permissions.filter((permission) => permission.code !== PROTECTED_PERMISSION),
    [permissions],
  )

  function startEditing(role: RoleDefinition) {
    setError('')
    setNotice('')
    setEditingCode(role.code)
    setEditName(role.name)
    setEditDescription(role.description ?? '')
    setEditPermissions(new Set(role.permission_codes))
  }

  async function createRole(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const created = await apiPost<RoleDefinition>('/admin/roles', {
        code: code.trim(),
        name: name.trim(),
        description: description.trim() || null,
        permission_codes: sortedCodes(selected),
      })
      setCode('')
      setName('')
      setDescription('')
      setSelected(new Set())
      setNotice(`Role ${created.name} created.`)
      await loadRoles()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function saveRole(event: FormEvent<HTMLFormElement>, role: RoleDefinition) {
    event.preventDefault()
    const changes: {
      name?: string
      description?: string | null
      permission_codes?: string[]
    } = {}
    const nextName = editName.trim()
    if (nextName && nextName !== role.name) changes.name = nextName
    const nextDescription = editDescription.trim() || null
    if (nextDescription !== (role.description ?? null)) changes.description = nextDescription
    if (role.code !== PROTECTED_ROLE) {
      const nextCodes = sortedCodes(editPermissions)
      const currentCodes = [...role.permission_codes].sort()
      if (nextCodes.join('|') !== currentCodes.join('|')) changes.permission_codes = nextCodes
    }
    if (Object.keys(changes).length === 0) {
      setNotice('No changes to save.')
      setEditingCode(null)
      return
    }

    setError('')
    setNotice('')
    setSaving(true)
    try {
      const updated = await apiPatch<RoleDefinition>(
        `/admin/roles/${encodeURIComponent(role.code)}`,
        changes,
      )
      setEditingCode(null)
      setNotice(`Role ${updated.name} updated.`)
      await loadRoles()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function toggleRoleActive(role: RoleDefinition) {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const updated = await apiPatch<RoleDefinition>(
        `/admin/roles/${encodeURIComponent(role.code)}`,
        { is_active: !role.is_active },
      )
      setNotice(`Role ${updated.name} ${updated.is_active ? 'activated' : 'deactivated'}.`)
      await loadRoles()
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
        <form className="role-form" onSubmit={createRole}>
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
            <button className="button button-primary" disabled={saving || !code.trim() || !name.trim()} type="submit">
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
                        {role.code === PROTECTED_ROLE ? (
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
                          <form className="role-edit-form" onSubmit={(event) => void saveRole(event, role)}>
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
                              {role.code === PROTECTED_ROLE ? (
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
                                disabled={saving || !editName.trim()}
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
                  onChange={() => onChange(toggled(selected, permission.code))}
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
