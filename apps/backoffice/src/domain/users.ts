import type { RoleDefinition, User } from '../types'
import { hasPermission, Permission, type PermissionSubject } from './permissions'

export interface UserAdminCapabilities {
  canReadUsers: boolean
  canManageUsers: boolean
  canManageRoles: boolean
  canCreateAccounts: boolean
}

export const TEMPORARY_PASSWORD_MIN_LENGTH = 12

export function userAdminCapabilities(user: PermissionSubject): UserAdminCapabilities {
  const canReadUsers = hasPermission(user, Permission.usersRead)
  const canManageUsers = hasPermission(user, Permission.usersManage)
  const canManageRoles = hasPermission(user, Permission.rolesManage)
  return {
    canReadUsers,
    canManageUsers,
    canManageRoles,
    canCreateAccounts: canManageUsers && canManageRoles,
  }
}

export function assignableRoles(
  roles: RoleDefinition[],
  permissions: readonly string[],
): RoleDefinition[] {
  return roles.filter(
    (candidate) =>
      candidate.is_active &&
      candidate.permission_codes.every((code) => permissions.includes(code)),
  )
}

export function resolveAssignableRole(
  roles: RoleDefinition[],
  currentRole: string,
  permissions: readonly string[],
): string {
  const assignable = assignableRoles(roles, permissions)
  if (assignable.some((candidate) => candidate.code === currentRole)) {
    return currentRole
  }
  const fallback =
    assignable.find((candidate) => candidate.code === 'reviewer') ??
    assignable.find((candidate) => candidate.code !== 'admin') ??
    assignable.find((candidate) => candidate.code === 'admin')
  return fallback?.code ?? currentRole
}

export function isTemporaryPasswordValid(value: string): boolean {
  return value.trim().length >= TEMPORARY_PASSWORD_MIN_LENGTH
}

export function temporaryPasswordError(value: string): string | null {
  return value.trim().length < TEMPORARY_PASSWORD_MIN_LENGTH
    ? 'Temporary passwords must contain at least 12 characters.'
    : null
}

export function usernameDraftChanged(user: User, draftName: string): boolean {
  return draftName.trim() !== user.username
}

export function canSaveUsername(draftName: string): boolean {
  return draftName.trim().length > 0
}
