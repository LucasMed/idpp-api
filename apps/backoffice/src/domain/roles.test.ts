import { describe, expect, it } from 'vitest'
import type { PermissionDefinition, RoleDefinition } from '../types'
import {
  PROTECTED_PERMISSION,
  PROTECTED_ROLE,
  assignablePermissionCatalog,
  buildRoleUpdateChanges,
  canSubmitRoleCreation,
  canSubmitRoleEdit,
  groupPermissions,
  isProtectedRole,
  sortedPermissionCodes,
  toggledPermission,
} from './roles'

function permission(code: string, name = code): PermissionDefinition {
  return { code, name, description: name }
}

function role(overrides: Partial<RoleDefinition> = {}): RoleDefinition {
  return {
    code: 'custom_editor',
    name: 'Custom Editor',
    description: 'Original description.',
    is_system: false,
    is_active: true,
    permission_codes: ['documents:read_all'],
    ...overrides,
  }
}

describe('role administration domain rules', () => {
  it('groups permissions by prefix and toggles selections', () => {
    const groups = groupPermissions([
      permission('users:read'),
      permission('documents:write'),
      permission('documents:read'),
    ])

    expect(groups.map(([prefix]) => prefix)).toEqual(['documents', 'users'])
    expect(groups[0][1].map((item) => item.code)).toEqual(['documents:write', 'documents:read'])
    expect(sortedPermissionCodes(new Set(['users:read', 'documents:read']))).toEqual([
      'documents:read',
      'users:read',
    ])

    const selected = new Set(['documents:read'])
    const toggled = toggledPermission(selected, 'users:read')
    expect([...toggled].sort()).toEqual(['documents:read', 'users:read'])
    expect([...selected]).toEqual(['documents:read'])
    expect([...toggledPermission(toggled, 'documents:read')]).toEqual(['users:read'])
  })

  it('filters the assignable permission catalog and identifies the protected role', () => {
    const permissions = [permission(PROTECTED_PERMISSION), permission('users:read')]
    expect(assignablePermissionCatalog(permissions).map((item) => item.code)).toEqual([
      'users:read',
    ])
    expect(isProtectedRole(PROTECTED_ROLE)).toBe(true)
    expect(isProtectedRole('reviewer')).toBe(false)
  })

  it('builds role update changes and skips permission edits on the protected admin role', () => {
    const custom = role()
    expect(
      buildRoleUpdateChanges(custom, {
        editName: ' Senior Editor ',
        editDescription: ' Updated description. ',
        editPermissions: new Set(['documents:read_all', 'documents:correct']),
      }),
    ).toEqual({
      name: 'Senior Editor',
      description: 'Updated description.',
      permission_codes: ['documents:correct', 'documents:read_all'],
    })

    expect(
      buildRoleUpdateChanges(custom, {
        editName: custom.name,
        editDescription: custom.description ?? '',
        editPermissions: new Set(custom.permission_codes),
      }),
    ).toEqual({})

    const admin = role({ code: PROTECTED_ROLE, name: 'Admin', permission_codes: [PROTECTED_PERMISSION] })
    expect(
      buildRoleUpdateChanges(admin, {
        editName: 'Administrator',
        editDescription: 'Updated.',
        editPermissions: new Set(['users:read']),
      }),
    ).toEqual({ name: 'Administrator', description: 'Updated.' })
  })

  it('validates role form submissions', () => {
    expect(canSubmitRoleCreation('custom_role', 'Custom Role')).toBe(true)
    expect(canSubmitRoleCreation(' ', 'Custom Role')).toBe(false)
    expect(canSubmitRoleCreation('custom_role', '  ')).toBe(false)
    expect(canSubmitRoleEdit(' Custom Role ')).toBe(true)
    expect(canSubmitRoleEdit('   ')).toBe(false)
  })
})
