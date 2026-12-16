import { useEffect, useMemo, useState } from 'react'
import type { RolesPagePorts } from '../../application/ports/roles'
import {
  createRole as createRoleUseCase,
  loadRoles as loadRolesUseCase,
  updateRole as updateRoleUseCase,
} from '../../application/useCases/roles'
import {
  assignablePermissionCatalog,
  buildRoleUpdateChanges,
  canSubmitRoleCreation,
  canSubmitRoleEdit,
} from '../../domain/roles'
import type { PermissionDefinition, RoleDefinition } from '../../types'
import { errorMessage } from '../../utils'

export interface UseRolesPageResult {
  roles: RoleDefinition[]
  permissions: PermissionDefinition[]
  assignablePermissions: PermissionDefinition[]
  code: string
  setCode: (value: string) => void
  name: string
  setName: (value: string) => void
  description: string
  setDescription: (value: string) => void
  selected: Set<string>
  setSelected: (next: Set<string>) => void
  editingCode: string | null
  setEditingCode: (code: string | null) => void
  editName: string
  setEditName: (value: string) => void
  editDescription: string
  setEditDescription: (value: string) => void
  editPermissions: Set<string>
  setEditPermissions: (next: Set<string>) => void
  error: string
  notice: string
  loading: boolean
  saving: boolean
  canCreateRole: boolean
  canSaveRoleEdit: boolean
  createRole: () => Promise<void>
  saveRole: (role: RoleDefinition) => Promise<void>
  toggleRoleActive: (role: RoleDefinition) => Promise<void>
  startEditing: (role: RoleDefinition) => void
}

export function useRolesPage(ports: RolesPagePorts): UseRolesPageResult {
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

  const rolesGateway = ports.roles

  useEffect(() => {
    let active = true
    loadRolesUseCase(rolesGateway)
      .then(({ roles: roleData, permissions: permissionData }) => {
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
  }, [rolesGateway])

  const assignablePermissions = useMemo(
    () => assignablePermissionCatalog(permissions),
    [permissions],
  )

  async function reloadRoles(): Promise<void> {
    const data = await loadRolesUseCase(rolesGateway)
    setRoles(data.roles)
    setPermissions(data.permissions)
  }

  function startEditing(role: RoleDefinition): void {
    setError('')
    setNotice('')
    setEditingCode(role.code)
    setEditName(role.name)
    setEditDescription(role.description ?? '')
    setEditPermissions(new Set(role.permission_codes))
  }

  async function createRole(): Promise<void> {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const created = await createRoleUseCase(rolesGateway, {
        code,
        name,
        description,
        selectedPermissions: selected,
      })
      setCode('')
      setName('')
      setDescription('')
      setSelected(new Set())
      setNotice(`Role ${created.name} created.`)
      await reloadRoles()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function saveRole(role: RoleDefinition): Promise<void> {
    const changes = buildRoleUpdateChanges(role, {
      editName,
      editDescription,
      editPermissions,
    })
    if (Object.keys(changes).length === 0) {
      setNotice('No changes to save.')
      setEditingCode(null)
      return
    }
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const updated = await updateRoleUseCase(rolesGateway, role.code, changes)
      setEditingCode(null)
      setNotice(`Role ${updated.name} updated.`)
      await reloadRoles()
    } catch (saveError) {
      setError(errorMessage(saveError))
    } finally {
      setSaving(false)
    }
  }

  async function toggleRoleActive(role: RoleDefinition): Promise<void> {
    setError('')
    setNotice('')
    setSaving(true)
    try {
      const updated = await updateRoleUseCase(rolesGateway, role.code, {
        is_active: !role.is_active,
      })
      setNotice(`Role ${updated.name} ${updated.is_active ? 'activated' : 'deactivated'}.`)
      await reloadRoles()
    } catch (actionError) {
      setError(errorMessage(actionError))
    } finally {
      setSaving(false)
    }
  }

  return {
    roles,
    permissions,
    assignablePermissions,
    code,
    setCode,
    name,
    setName,
    description,
    setDescription,
    selected,
    setSelected,
    editingCode,
    setEditingCode,
    editName,
    setEditName,
    editDescription,
    setEditDescription,
    editPermissions,
    setEditPermissions,
    error,
    notice,
    loading,
    saving,
    canCreateRole: canSubmitRoleCreation(code, name),
    canSaveRoleEdit: canSubmitRoleEdit(editName),
    createRole,
    saveRole,
    toggleRoleActive,
    startEditing,
  }
}
