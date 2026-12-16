import { describe, expect, it } from 'vitest'
import type { RoleDefinition, User } from '../types'
import { Permission } from './permissions'
import {
  assignableRoles,
  canSaveUsername,
  isTemporaryPasswordValid,
  resolveAssignableRole,
  temporaryPasswordError,
  userAdminCapabilities,
  usernameDraftChanged,
} from './users'

function role(overrides: Partial<RoleDefinition> = {}): RoleDefinition {
  return {
    code: 'reviewer',
    name: 'Reviewer',
    description: null,
    is_system: true,
    is_active: true,
    permission_codes: [],
    ...overrides,
  }
}

function user(overrides: Partial<User> = {}): User {
  return {
    id: 'user-1',
    username: 'alice',
    role: 'reviewer',
    is_active: true,
    must_change_password: false,
    ...overrides,
  }
}

describe('user administration domain rules', () => {
  it('derives capabilities from permissions', () => {
    expect(
      userAdminCapabilities({
        permissions: [Permission.usersRead, Permission.usersManage, Permission.rolesManage],
      }),
    ).toEqual({
      canReadUsers: true,
      canManageUsers: true,
      canManageRoles: true,
      canCreateAccounts: true,
    })
    expect(userAdminCapabilities({ permissions: [Permission.usersManage] })).toEqual({
      canReadUsers: false,
      canManageUsers: true,
      canManageRoles: false,
      canCreateAccounts: false,
    })
  })

  it('filters assignable roles and resolves a fallback role', () => {
    const roles = [
      role({ code: 'admin', name: 'Admin', permission_codes: [Permission.rolesManage] }),
      role({ code: 'reviewer', name: 'Reviewer', permission_codes: [Permission.reviewCasesRead] }),
      role({ code: 'inactive', name: 'Inactive', is_active: false }),
    ]

    expect(assignableRoles(roles, [Permission.rolesManage]).map((item) => item.code)).toEqual([
      'admin',
    ])
    expect(resolveAssignableRole(roles, 'reviewer', [Permission.reviewCasesRead])).toBe('reviewer')
    expect(resolveAssignableRole(roles, 'unknown', [Permission.reviewCasesRead, Permission.rolesManage])).toBe(
      'reviewer',
    )
    expect(resolveAssignableRole(roles, 'unknown', [Permission.rolesManage])).toBe('admin')
    expect(resolveAssignableRole([], 'reviewer', [])).toBe('reviewer')
  })

  it('validates temporary passwords and username drafts', () => {
    expect(isTemporaryPasswordValid('  temporary password 123  ')).toBe(true)
    expect(isTemporaryPasswordValid('short')).toBe(false)
    expect(temporaryPasswordError('short')).toBe(
      'Temporary passwords must contain at least 12 characters.',
    )
    expect(temporaryPasswordError('temporary password 123')).toBeNull()

    const target = user({ username: 'alice' })
    expect(usernameDraftChanged(target, 'alice')).toBe(false)
    expect(usernameDraftChanged(target, '  alice-renamed  ')).toBe(true)
    expect(canSaveUsername('   ')).toBe(false)
    expect(canSaveUsername('alice-renamed')).toBe(true)
  })
})
