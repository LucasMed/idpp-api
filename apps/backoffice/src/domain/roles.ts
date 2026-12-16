import type { PermissionDefinition, RoleDefinition } from '../types'

export const PROTECTED_PERMISSION = 'roles:manage'
export const PROTECTED_ROLE = 'admin'

export type PermissionGroup = [string, PermissionDefinition[]]

export interface RoleUpdateChanges {
  name?: string
  description?: string | null
  permission_codes?: string[]
  is_active?: boolean
}

export interface RoleEditDraft {
  editName: string
  editDescription: string
  editPermissions: ReadonlySet<string>
}

export function groupPermissions(permissions: PermissionDefinition[]): PermissionGroup[] {
  const groups = new Map<string, PermissionDefinition[]>()
  for (const permission of permissions) {
    const prefix = permission.code.split(':')[0]
    const group = groups.get(prefix) ?? []
    group.push(permission)
    groups.set(prefix, group)
  }
  return [...groups.entries()].sort(([left], [right]) => left.localeCompare(right))
}

export function toggledPermission(
  current: ReadonlySet<string>,
  value: string,
): Set<string> {
  const next = new Set(current)
  if (next.has(value)) next.delete(value)
  else next.add(value)
  return next
}

export function sortedPermissionCodes(codes: ReadonlySet<string>): string[] {
  return [...codes].sort()
}

export function assignablePermissionCatalog(
  permissions: PermissionDefinition[],
): PermissionDefinition[] {
  return permissions.filter((permission) => permission.code !== PROTECTED_PERMISSION)
}

export function isProtectedRole(code: string): boolean {
  return code === PROTECTED_ROLE
}

export function buildRoleUpdateChanges(
  role: RoleDefinition,
  draft: RoleEditDraft,
): RoleUpdateChanges {
  const changes: RoleUpdateChanges = {}
  const nextName = draft.editName.trim()
  if (nextName && nextName !== role.name) changes.name = nextName
  const nextDescription = draft.editDescription.trim() || null
  if (nextDescription !== (role.description ?? null)) {
    changes.description = nextDescription
  }
  if (!isProtectedRole(role.code)) {
    const nextCodes = sortedPermissionCodes(draft.editPermissions)
    const currentCodes = [...role.permission_codes].sort()
    if (nextCodes.join('|') !== currentCodes.join('|')) {
      changes.permission_codes = nextCodes
    }
  }
  return changes
}

export function canSubmitRoleCreation(code: string, name: string): boolean {
  return code.trim().length > 0 && name.trim().length > 0
}

export function canSubmitRoleEdit(name: string): boolean {
  return name.trim().length > 0
}
